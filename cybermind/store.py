"""Qdrant for dense vectors, BM25 for exact terms, fused with reciprocal rank.

Why both: embeddings are great at "how did the attackers get in?" but weak at
"CVE-2024-3400" or "185.220.101.4", where one exact token is the whole query.
BM25 catches those. Reciprocal rank fusion combines the two lists without
having to calibrate their scores against each other.

Qdrant runs embedded (a folder on disk, no server). The same code works against
a Qdrant server by passing a URL instead of a path.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from qdrant_client import QdrantClient, models
from rank_bm25 import BM25Okapi

from .ingest import Chunk

COLLECTION = "chunks"
# keep identifiers whole: CVE-2024-3400, 10.0.0.12, T1566.001, sha256 prefixes
TOKEN = re.compile(r"cve-\d{4}-\d+|\d{1,3}(?:\.\d{1,3}){3}|t\d{4}(?:\.\d{3})?|[a-f0-9]{32,64}|[a-z0-9]+")
STOP = set("a an and are as at be by for from has have in is it its of on or that the this to was were what when where which who why how with did does do".split())


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


@dataclass
class Hit:
    chunk_id: str
    score: float
    payload: dict
    dense_rank: int | None = None
    sparse_rank: int | None = None


class Store:
    def __init__(self, data_dir: Path, dim: int, url: str | None = None):
        data_dir.mkdir(parents=True, exist_ok=True)
        self.client = QdrantClient(url=url) if url else QdrantClient(path=str(data_dir / "qdrant"))
        self.dim = dim
        self.chunks_file = data_dir / "chunks.jsonl"
        self.lock = threading.RLock()
        if not self.client.collection_exists(COLLECTION):
            self.client.create_collection(COLLECTION, vectors_config=models.VectorParams(
                size=dim, distance=models.Distance.COSINE))
        self._chunks: dict[str, dict] = {}
        if self.chunks_file.exists():
            for line in self.chunks_file.read_text().splitlines():
                if line.strip():
                    d = json.loads(line)
                    self._chunks[d["id"]] = d
        self._rebuild_bm25()

    # -- writing
    def add(self, chunks: list[Chunk], vectors: np.ndarray) -> None:
        with self.lock:
            if chunks:
                self.delete_doc(chunks[0].doc_id)
            self.client.upsert(COLLECTION, points=[
                models.PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, c.id)), vector=v.tolist(),
                                   payload={**c.payload(), "chunk_id": c.id})
                for c, v in zip(chunks, vectors, strict=True)])
            for c in chunks:
                self._chunks[c.id] = {"id": c.id, **c.payload()}
            self._save()

    def delete_doc(self, doc_id: str) -> int:
        with self.lock:
            self.client.delete(COLLECTION, points_selector=models.FilterSelector(filter=models.Filter(
                must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))])))
            gone = [k for k, v in self._chunks.items() if v["doc_id"] == doc_id]
            for k in gone:
                del self._chunks[k]
            self._save()
            return len(gone)

    def _save(self) -> None:
        tmp = self.chunks_file.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(c) + "\n" for c in self._chunks.values()))
        tmp.replace(self.chunks_file)
        self._rebuild_bm25()

    def _rebuild_bm25(self) -> None:
        self._ids = list(self._chunks)
        corpus = [tokens(self._chunks[i]["heading"] + " " + self._chunks[i]["text"]) for i in self._ids]
        self._bm25 = BM25Okapi(corpus) if corpus else None

    # -- reading
    def documents(self) -> list[dict]:
        docs: dict[str, dict] = {}
        for c in self._chunks.values():
            d = docs.setdefault(c["doc_id"], {"doc_id": c["doc_id"], "title": c["title"], "chunks": 0})
            d["chunks"] += 1
        return sorted(docs.values(), key=lambda d: d["title"].lower())

    def count(self) -> int:
        return len(self._chunks)

    def search(self, query: str, qvec: np.ndarray, k: int, candidates: int,
               rrf_k: int = 60) -> list[Hit]:
        with self.lock:
            if not self._chunks:
                return []
            res = self.client.query_points(COLLECTION, query=qvec.tolist(), limit=candidates,
                                           with_payload=True).points
            dense = [p.payload["chunk_id"] for p in res]
            sparse: list[str] = []
            q = tokens(query)
            if self._bm25 is not None and q:
                scores = self._bm25.get_scores(q)
                order = np.argsort(-scores)[:candidates]
                sparse = [self._ids[i] for i in order if scores[i] > 0]
            fused: dict[str, Hit] = {}
            for rank, cid in enumerate(dense):
                h = fused.setdefault(cid, Hit(cid, 0.0, self._chunks[cid]))
                h.score += 1.0 / (rrf_k + rank + 1)
                h.dense_rank = rank + 1
            for rank, cid in enumerate(sparse):
                h = fused.setdefault(cid, Hit(cid, 0.0, self._chunks[cid]))
                h.score += 1.0 / (rrf_k + rank + 1)
                h.sparse_rank = rank + 1
            return sorted(fused.values(), key=lambda h: -h.score)[:k]

    def close(self) -> None:
        self.client.close()
