"""Embeddings.

fastembed runs BAAI/bge-small-en-v1.5 locally on ONNX: 384 dimensions, ~130 MB
download on first use, no GPU and no PyTorch. bge models want a short
instruction in front of *queries* (not documents), which noticeably helps
short security questions match long report paragraphs.

HashEmbedder is a deterministic bag-of-words stand-in for tests and machines
that can't download the model. It is not a real semantic model.
"""
from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache

import numpy as np

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
WORD = re.compile(r"[a-z0-9][a-z0-9\-_.]*")


class FastEmbedder:
    dim = 384

    def __init__(self, model: str):
        import os
        from fastembed import TextEmbedding
        # FASTEMBED_CACHE lets a deploy download the model at build time instead of on first request
        self.model = TextEmbedding(model, cache_dir=os.environ.get("FASTEMBED_CACHE") or None)
        self.name = model

    def documents(self, texts: list[str]) -> np.ndarray:
        return np.asarray(list(self.model.embed(texts)), dtype=np.float32)

    def query(self, text: str) -> np.ndarray:
        return np.asarray(next(iter(self.model.embed([QUERY_PREFIX + text]))), dtype=np.float32)


class HashEmbedder:
    dim = 384
    name = "hash-bow"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for w in WORD.findall(text.lower()):
            h = int(hashlib.md5(w.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 9) & 1 else -1.0
        n = math.sqrt(float((v * v).sum())) or 1.0
        return v / n

    def documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), np.float32)

    def query(self, text: str) -> np.ndarray:
        return self._vec(text)


@lru_cache(maxsize=1)
def get_embedder(kind: str, model: str):
    return HashEmbedder() if kind == "hash" else FastEmbedder(model)
