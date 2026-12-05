"""Evaluate retrieval and answers on a small labelled question set.

    python -m cybermind.evaluate                       # samples/ + samples/eval.json
    python -m cybermind.evaluate --docs reports/ --set my_eval.json

Metrics:
  hit@k        the expected text appears in one of the top-k retrieved chunks
  MRR          1 / rank of the first chunk that contains it
  answer hit   the expected text appears in the answer itself
  grounded     mean groundedness score of answered questions (see grounding.py)
  refusals     out-of-scope questions answered with the refusal, as they should be
"""
from __future__ import annotations

import argparse
import json
import tempfile
from dataclasses import replace
from pathlib import Path

from .config import settings
from .rag import ALLOWED, Engine


def run(docs: Path, qset: Path, cfg=None) -> dict:
    cfg = cfg or settings
    with tempfile.TemporaryDirectory() as tmp:
        eng = Engine(replace(cfg, data_dir=Path(tmp)))
        for f in sorted(docs.iterdir()):
            if f.suffix.lower() in ALLOWED:
                eng.ingest(f.name, f.read_bytes())
        rows, hits, rr, ans_hits, grounded, refusals = [], 0, 0.0, 0, [], [0, 0]
        cases = json.loads(qset.read_text())
        answerable = [c for c in cases if c["expect"]]
        for c in cases:
            out = eng.answer(c["q"])
            g = out["grounding"]
            if not c["expect"]:
                refusals[1] += 1
                refusals[0] += int(bool(g.get("refused")))
                rows.append((c["q"], "-", "refused" if g.get("refused") else "ANSWERED", g.get("score")))
                continue
            want = [e.lower() for e in c["expect"]]
            rank = next((i + 1 for i, s in enumerate(out["sources"])
                         if all(w in s["text"].lower() for w in want)), None)
            hits += int(rank is not None)
            rr += 1 / rank if rank else 0
            ah = all(w in out["answer"].lower() for w in want)
            ans_hits += int(ah)
            if g.get("score") is not None:
                grounded.append(g["score"])
            rows.append((c["q"], rank or "miss", "yes" if ah else "no", g.get("score")))
        n = len(answerable)
        return {"backend": out.get("backend"), "embedder": eng.embedder.name, "questions": len(cases),
                f"hit@{cfg.top_k}": round(hits / n, 3), "mrr": round(rr / n, 3),
                "answer_hit": round(ans_hits / n, 3),
                "grounded": round(sum(grounded) / len(grounded), 3) if grounded else None,
                "refusals": f"{refusals[0]}/{refusals[1]}", "rows": rows}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--docs", type=Path, default=Path("samples"))
    p.add_argument("--set", type=Path, default=Path("samples/eval.json"))
    args = p.parse_args()
    r = run(args.docs, args.set)
    print(f"\n{'question':<62}{'rank':>6}{'answer':>9}{'grounded':>10}")
    for q, rank, ah, g in r.pop("rows"):
        print(f"{q[:60]:<62}{rank!s:>6}{ah:>9}{'' if g is None else g:>10}")
    print("\n" + "  ".join(f"{k}: {v}" for k, v in r.items()))


if __name__ == "__main__":
    main()
