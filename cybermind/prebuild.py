"""Build step for the hosted demo: index the seed reports and pre-embed every source
sentence, so a cold start on a small instance doesn't spend minutes doing it.

    CYBERMIND_DATA=data-demo SEED_DIRS=samples,test-report python -m cybermind.prebuild
"""
from __future__ import annotations

import time

from . import app  # importing app indexes SEED_DIRS into CYBERMIND_DATA (see app._seed)
from .grounding import _cache, save_cache, warm
from .config import settings


def main() -> None:
    t0 = time.perf_counter()
    eng = app.engine
    with eng.store.lock:
        texts = [c["text"] for c in eng.store._chunks.values()]
    warm(eng.embedder, texts)
    save_cache(settings.data_dir / "sentences.npz")
    eng.store.close()
    print(f"prebuilt {len(eng.store.documents())} docs, {len(texts)} chunks, "
          f"{len(_cache)} sentence vectors in {time.perf_counter() - t0:.1f}s -> {settings.data_dir}")


if __name__ == "__main__":
    main()
