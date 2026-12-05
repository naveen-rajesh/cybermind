"""The pipeline: ingest documents, answer questions, check the answers."""
from __future__ import annotations

import logging
import time
from typing import Iterator

from .config import Settings, settings
from .embed import get_embedder
from .grounding import check, warm
from .ingest import chunk_document
from .prompts import REFUSAL
from .llm import Extractive, pick_backend
from .store import Store

ALLOWED = (".pdf", ".md", ".markdown", ".txt", ".html", ".htm")


log = logging.getLogger("cybermind")
# non-breaking / typographic hyphens and spaces -> plain ASCII
PLAIN = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u00a0": " ", "\u202f": " "})


class Engine:
    def __init__(self, cfg: Settings = settings, backend=None):
        self.cfg = cfg
        self.embedder = get_embedder(cfg.embedder, cfg.embed_model)
        self.store = Store(cfg.data_dir, self.embedder.dim)
        self._backend = backend

    def backend(self):
        if self._backend is not None:
            return self._backend, f"{self._backend.name} (pinned)"
        return pick_backend()

    def ingest(self, name: str, data: bytes) -> dict:
        if not name.lower().endswith(ALLOWED):
            raise ValueError(f"Unsupported file type. Use one of: {', '.join(ALLOWED)}")
        t0 = time.perf_counter()
        doc_id, title, chunks = chunk_document(name, data, self.cfg.chunk_words, self.cfg.chunk_overlap)
        if not chunks:
            raise ValueError("No readable text found (a scanned PDF needs OCR first).")
        vecs = self.embedder.documents([f"{c.title}. {c.heading}. {c.text}" for c in chunks])
        self.store.add(chunks, vecs)
        # embed every source sentence now, while nobody is waiting, so the grounding
        # check at question time only has to embed the answer
        warm(self.embedder, [c.text for c in chunks])
        return {"doc_id": doc_id, "title": title, "chunks": len(chunks),
                "ms": round((time.perf_counter() - t0) * 1000)}

    def retrieve(self, question: str):
        qv = self.embedder.query(question)
        return self.store.search(question, qv, self.cfg.top_k, self.cfg.candidates)

    def ask(self, question: str) -> Iterator[tuple[str, object]]:
        """Yields ("sources", [...]), ("token", str)*, ("done", {...})."""
        t0 = time.perf_counter()
        hits = self.retrieve(question)
        backend, why = self.backend()
        yield "sources", {"model": why, "sources": [
            {"n": i + 1, "title": h.payload["title"], "heading": h.payload["heading"],
             "page": h.payload.get("page"), "text": h.payload["text"],
             "dense_rank": h.dense_rank, "keyword_rank": h.sparse_rank}
            for i, h in enumerate(hits)]}
        retrieve_ms = round((time.perf_counter() - t0) * 1000)
        parts: list[str] = []
        backend_name = backend.name
        if hits:
            try:
                for tok in backend.stream(question, hits):
                    tok = tok.translate(PLAIN)   # models like non-breaking hyphens; IOCs need real ones
                    parts.append(tok)
                    yield "token", tok
            except Exception as e:
                # the model failed (down, rate-limited, bad key): still answer, from the sources
                log.warning("LLM backend %s failed: %s", backend.name, e)
                if not parts:
                    backend_name = f"extractive (model unavailable: {str(e)[:120]})"
                    for tok in Extractive().stream(question, hits):
                        parts.append(tok)
                        yield "token", tok
        else:
            msg = "No documents yet. Upload a report and ask again."
            parts.append(msg)
            yield "token", msg
        answer = "".join(parts).strip()
        t_llm = time.perf_counter()
        if not hits:
            grounding = {"score": None, "sentences": []}
        elif answer.rstrip(".").lower() == REFUSAL.rstrip(".").lower():
            grounding = {"score": None, "refused": True, "sentences": [
                {"text": answer, "cites": [], "label": "exempt", "score": 1.0, "evidence": None, "source": None, "missing_ids": []}]}
        else:
            grounding = check(answer, hits, self.embedder)
        log.warning("ask timing: retrieve %d ms, model %d ms, check %d ms", retrieve_ms,
                    (t_llm - t0) * 1000 - retrieve_ms, (time.perf_counter() - t_llm) * 1000)
        yield "done", {"answer": answer, "grounding": grounding, "retrieve_ms": retrieve_ms,
                       "total_ms": round((time.perf_counter() - t0) * 1000), "backend": backend_name}

    def answer(self, question: str) -> dict:
        out = {}
        for kind, val in self.ask(question):
            if kind == "sources":
                out["sources"] = val["sources"]
            elif kind == "done":
                out.update(val)
        return out
