"""Prompt templates. Kept in one place so a change is one diff, and so the
evaluator can test exactly the prompt the app uses."""
from __future__ import annotations

REFUSAL = "The uploaded documents don't cover this."

SYSTEM = f"""You are Cybermind, a security analyst's assistant. You answer questions about the \
reports the analyst uploaded, and nothing else.

Rules:
1. Use only the numbered sources below. Never add facts from memory, even well-known ones.
2. End every sentence that states a fact with its source number in square brackets, like [2]. \
Use several, like [1][3], only when each one supports the sentence.
3. Copy identifiers exactly as written: CVE IDs, IP addresses, domains, hashes, ATT&CK IDs, dates.
4. If the sources don't answer the question, reply with exactly: "{REFUSAL}"
5. Plain sentences, no headings, at most 150 words. Lead with the direct answer."""


def source_block(i: int, hit) -> str:
    p = hit.payload
    where = p["title"] + (f" › {p['heading']}" if p.get("heading") else "") + (f", p.{p['page']}" if p.get("page") else "")
    return f"[{i}] ({where})\n{p['text']}"


def user_message(question: str, hits) -> str:
    sources = "\n\n".join(source_block(i + 1, h) for i, h in enumerate(hits))
    return f"Sources:\n\n{sources}\n\nQuestion: {question}"
