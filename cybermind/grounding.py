"""Groundedness: is each sentence of the answer actually backed by what it cites?

For every sentence:
  1. Identifiers first. A CVE ID, IP, hash, ATT&CK ID or number that isn't in
     the cited sources is a hard fail: that's the classic RAG hallucination,
     and in security a wrong IOC is worse than no answer.
  2. Then support: compare the sentence with every sentence of its cited
     sources, using embedding similarity and how many of its content words
     appear in the source. The best match decides.
  3. A sentence with no citation can still be supported by some source, but it
     only counts half: the reader has no way to check it.

Labels: supported (1.0), weak (0.5), unsupported (0.0). The answer's score is
the average over sentences that make a claim; the refusal sentence is exempt.
This is a cheap, deterministic check, not an LLM judge: it runs on every
answer in milliseconds and gives the same result every time.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import numpy as np

from .llm import split_sentences
from .prompts import REFUSAL
from .store import tokens

CITE = re.compile(r"\[(\d+)\]")
IDENT = re.compile(r"\bCVE-\d{4}-\d{4,}\b|\b\d{1,3}(?:\.\d{1,3}){3}\b|\bT\d{4}(?:\.\d{3})?\b"
                   r"|\b[a-fA-F0-9]{32,64}\b|\b\d[\d,.:/%-]*\d\b|\b\d\b")

# embedding cosine ranges that mean "unrelated" -> "same claim", per embedder
CALIBRATION = {"hash-bow": (0.15, 0.75)}
DEFAULT_CAL = (0.55, 0.88)   # bge-small cosines sit high even for loosely related text


@dataclass
class SentenceCheck:
    text: str
    cites: list[int]
    label: str            # supported | weak | unsupported | exempt
    score: float
    evidence: str | None  # best-matching source sentence
    source: int | None
    missing_ids: list[str]


def _units(text: str) -> list[str]:
    """Source sentences, plus each pair of neighbours: answers often merge two adjacent facts
    into one sentence, and neither source sentence alone covers it."""
    ss = [s for s in split_sentences(text) if len(s) > 12] or [text]
    return ss + [f"{a} {b}" for a, b in zip(ss, ss[1:])]


_cache: dict[tuple[str, str], np.ndarray] = {}


def _embed(embedder, texts: list[str]) -> np.ndarray:
    """Embed with a small cache: the same source sentences come back question after question."""
    name = getattr(embedder, "name", "")
    todo = [t for t in dict.fromkeys(texts) if (name, t) not in _cache]
    if todo:
        if len(_cache) > 200000:
            _cache.clear()
        for t, v in zip(todo, embedder.documents(todo), strict=True):
            _cache[(name, t)] = v
    return np.array([_cache[(name, t)] for t in texts]) if texts else np.zeros((0, 1))


def save_cache(path) -> None:
    keys = list(_cache)
    np.savez_compressed(path, vecs=np.array([_cache[k] for k in keys], dtype=np.float32) if keys else np.zeros((0, 384)),
                        names=np.array([k[0] for k in keys]), texts=np.array([k[1] for k in keys]))


def load_cache(path) -> int:
    with np.load(path, allow_pickle=False) as z:
        for n, t, v in zip(z["names"], z["texts"], z["vecs"], strict=True):
            _cache[(str(n), str(t))] = v
    return len(_cache)


def warm(embedder, texts: list[str]) -> None:
    """Pre-embed the sentence units of these passages (called at ingest)."""
    _embed(embedder, [u for t in texts for u in _units(t)])


def _norm_id(s: str) -> str:
    return s.lower().replace(",", "")


def check(answer: str, hits, embedder) -> dict:
    sources = [h.payload["text"] for h in hits]
    src_sents = [_units(t) for t in sources]
    lo, hi = CALIBRATION.get(getattr(embedder, "name", ""), DEFAULT_CAL)

    answer_sents = split_sentences(answer)
    # Only embed the sources the answer actually cites (all of them if it cites none):
    # on a small CPU, embedding every sentence of six passages is most of the latency.
    cited = {int(n) for n in CITE.findall(answer) if 1 <= int(n) <= len(sources)} or set(range(1, len(sources) + 1))
    flat = [(si, s) for si, ss in enumerate(src_sents) if si + 1 in cited for s in ss]
    vecs = _embed(embedder, [s for _, s in flat] + [CITE.sub("", a).strip() for a in answer_sents])
    src_vecs, ans_vecs = vecs[:len(flat)], vecs[len(flat):]
    results: list[SentenceCheck] = []

    for ai, sent in enumerate(answer_sents):
        cites = [int(n) for n in CITE.findall(sent)]
        bare = CITE.sub("", sent).strip()
        if REFUSAL.lower().rstrip(".") in bare.lower() or len(tokens(bare)) < 3:
            results.append(SentenceCheck(sent, cites, "exempt", 1.0, None, None, []))
            continue
        valid = [c for c in cites if 1 <= c <= len(sources)]
        pool = valid or list(range(1, len(sources) + 1))
        cited_text = " ".join(sources[c - 1] for c in pool).lower()
        missing = [i for i in IDENT.findall(bare) if _norm_id(i) not in cited_text.replace(",", "")]

        best, best_src, best_s = 0.0, None, None
        if flat:
            qv = ans_vecs[ai]
            claim = set(tokens(bare))
            for (si, s), v in zip(flat, src_vecs, strict=True):
                if si + 1 not in pool:
                    continue
                cos = float(np.dot(qv, v) / ((np.linalg.norm(qv) * np.linalg.norm(v)) or 1.0))
                sem = min(max((cos - lo) / (hi - lo), 0.0), 1.0)
                lex = len(claim & set(tokens(s))) / max(len(claim), 1)
                score = 0.5 * sem + 0.5 * lex
                if score > best:
                    best, best_src, best_s = score, si + 1, s

        if missing:
            label = "unsupported"
        elif best >= 0.55:
            label = "supported" if valid else "weak"
        elif best >= 0.35:
            label = "weak"
        else:
            label = "unsupported"
        if cites and not valid:
            label = "unsupported"        # cites a source that doesn't exist
        results.append(SentenceCheck(sent, cites, label, round(best, 3), best_s, best_src, missing))

    claims = [r for r in results if r.label != "exempt"]
    value = {"supported": 1.0, "weak": 0.5, "unsupported": 0.0}
    score = round(sum(value[r.label] for r in claims) / len(claims), 3) if claims else None
    return {"score": score, "refused": bool(results) and all(r.label == "exempt" for r in results)
            and REFUSAL.lower()[:20] in answer.lower(),
            "sentences": [asdict(r) for r in results]}
