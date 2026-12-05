"""LLM backends, all streaming tokens.

- ollama:     a local model on your own machine (free, private; default)
- openai:     any OpenAI-compatible API (Groq, OpenAI, Gemini's compatible endpoint...)
- extractive: no model at all; answers with the best-matching source sentences.
              Used automatically when no model is reachable, so the app never
              just breaks, and handy as a baseline in evaluation.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Iterator

import httpx

from .config import settings
from .prompts import REFUSAL, SYSTEM, user_message
from .store import tokens

SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT.split(text.strip()) if s.strip()]


log = logging.getLogger("cybermind")

class Ollama:
    name = "ollama"

    def __init__(self, url: str, model: str):
        self.url, self.model = url.rstrip("/"), model

    def available(self) -> tuple[bool, str]:
        try:
            tags = httpx.get(f"{self.url}/api/tags", timeout=2).json().get("models", [])
        except Exception:
            return False, f"Ollama isn't running at {self.url}"
        names = {t.get("name", "").split(":")[0] for t in tags} | {t.get("name", "") for t in tags}
        if self.model not in names:
            return False, f"Ollama is running but '{self.model}' isn't pulled (ollama pull {self.model})"
        return True, f"{self.model} via Ollama"

    def stream(self, question: str, hits) -> Iterator[str]:
        body = {"model": self.model, "stream": True, "options": {"temperature": 0.1},
                "messages": [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": user_message(question, hits)}]}
        with httpx.stream("POST", f"{self.url}/api/chat", json=body, timeout=120) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if line.strip():
                    d = json.loads(line)
                    if d.get("message", {}).get("content"):
                        yield d["message"]["content"]


class OpenAICompatible:
    name = "openai"

    # tried in order if the configured model isn't available to this key
    FALLBACKS = ("llama-3.3-70b-versatile", "openai/gpt-oss-120b", "llama-3.1-8b-instant", "openai/gpt-oss-20b")
    _resolved: dict[tuple[str, str], str] = {}

    def __init__(self, base: str, model: str, key: str):
        self.base, self.model, self.key = base.rstrip("/"), model, key
        if key:
            self.model = self._resolve(model)

    def _resolve(self, want: str) -> str:
        """Ask the provider which models this key can use, once, and pick the first good one."""
        cache_key = (self.base, want)
        if cache_key not in self._resolved:
            try:
                r = httpx.get(f"{self.base}/models", headers={"Authorization": f"Bearer {self.key}"}, timeout=10)
                r.raise_for_status()
                have = {m["id"] for m in r.json().get("data", [])}
                pick = next((m for m in (want, *self.FALLBACKS) if m in have), want)
                if pick != want:
                    log.warning("model %s isn't available to this key; using %s", want, pick)
                self._resolved[cache_key] = pick
            except Exception as e:      # can't list models: just try the configured one
                log.warning("couldn't list models (%s); using %s", e, want)
                return want
        return self._resolved[cache_key]

    def available(self) -> tuple[bool, str]:
        return (bool(self.key), f"{self.model} via {httpx.URL(self.base).host}" if self.key
                else "OPENAI_API_KEY isn't set")

    def stream(self, question: str, hits) -> Iterator[str]:
        body = {"model": self.model, "stream": True, "temperature": 0.1,
                "messages": [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": user_message(question, hits)}]}
        if "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"   # reasoning models think before writing; keep it short
        headers = {"Authorization": f"Bearer {self.key}"}
        with httpx.stream("POST", f"{self.base}/chat/completions", json=body, headers=headers,
                          timeout=120) as r:
            if r.status_code >= 400:
                r.read()
                raise RuntimeError(f"{self.model} returned {r.status_code}: {r.text[:300]}")
            for line in r.iter_lines():
                if not line.startswith("data:") or line.strip() == "data: [DONE]":
                    continue
                delta = json.loads(line[5:])["choices"][0].get("delta", {}).get("content")
                if delta:
                    yield delta


class Extractive:
    name = "extractive"

    def available(self) -> tuple[bool, str]:
        return True, "no model: answering with source sentences"

    def stream(self, question: str, hits) -> Iterator[str]:
        q = set(tokens(question))
        scored = []
        for i, h in enumerate(hits):
            for s in split_sentences(h.payload["text"]):
                overlap = len(q & set(tokens(s)))
                if overlap:
                    scored.append((overlap / (len(q) ** 0.5 + 1), i + 1, s))
        scored.sort(key=lambda x: -x[0])
        if not scored or scored[0][0] < 0.5:
            yield REFUSAL
            return
        picked, seen = [], set()
        for score, n, s in scored:
            if s in seen or score < scored[0][0] * 0.5:
                continue
            seen.add(s)
            s = s.rstrip()
            picked.append(f"{s[:-1] if s.endswith('.') else s} [{n}].")
            if len(picked) == 3:
                break
        for i, p in enumerate(picked):
            yield ("" if i == 0 else " ") + p


def pick_backend():
    """The configured backend if it's reachable, otherwise extractive."""
    want = settings.llm
    if want == "ollama":
        b = Ollama(settings.ollama_url, settings.ollama_model)
    elif want == "openai":
        b = OpenAICompatible(settings.openai_base, settings.openai_model, settings.openai_key)
    else:
        b = Extractive()
    ok, why = b.available()
    if ok:
        return b, why
    return Extractive(), f"{why}; falling back to extractive answers"
