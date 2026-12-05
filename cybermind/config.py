"""Settings, all overridable with environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path(_env("CYBERMIND_DATA", "data"))

    # embeddings: "fastembed" (default, runs locally) or "hash" (offline tests only)
    embedder: str = _env("EMBEDDER", "fastembed")
    embed_model: str = _env("EMBED_MODEL", "BAAI/bge-small-en-v1.5")

    # chunking, in words: ~220 words is roughly 300 tokens
    chunk_words: int = int(_env("CHUNK_WORDS", "220"))
    chunk_overlap: int = int(_env("CHUNK_OVERLAP", "40"))

    # retrieval
    top_k: int = int(_env("TOP_K", "6"))
    candidates: int = int(_env("CANDIDATES", "24"))

    # LLM: "ollama", "openai" (any OpenAI-compatible API: OpenAI, Groq, Gemini...), or "extractive"
    llm: str = _env("LLM", "ollama")
    ollama_url: str = _env("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = _env("OLLAMA_MODEL", "llama3.2")
    openai_base: str = _env("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
    openai_model: str = _env("OPENAI_MODEL", "llama-3.1-8b-instant")
    openai_key: str = _env("OPENAI_API_KEY", "")

    max_upload_mb: int = int(_env("MAX_UPLOAD_MB", "20"))

    # public demo mode: preload SEED_DIRS, protect those docs, cap and rate-limit visitors
    demo: bool = _env("DEMO", "0") == "1"
    seed_dirs: str = _env("SEED_DIRS", "")
    demo_max_uploads: int = int(_env("DEMO_MAX_UPLOADS", "8"))
    demo_asks_per_10min: int = int(_env("DEMO_ASKS_PER_10MIN", "25"))


settings = Settings()
