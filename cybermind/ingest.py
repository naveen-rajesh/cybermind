"""Turn uploaded reports into chunks that keep their place in the document.

Security reports are structured (Executive summary, Timeline, IOCs...), and a
chunk that knows it came from "Indicators of compromise" retrieves and cites
far better than one that's just "words 880-1100". So chunks never cross a
heading, each carries its heading path and page, and long sections are cut
into overlapping windows so a sentence on the boundary appears in both.
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import settings

HEADING_MD = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
# PDFs lose markdown, so guess headings: short lines that are numbered ("3.2 Timeline")
# or Title Case. Wrapped body lines are mostly lowercase words, which keeps them out.
HEADING_PLAIN = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?[A-Z][A-Za-z0-9 ,&/()'\-:]{2,70}$")
NUMBERED = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z]")


def looks_like_heading(line: str) -> bool:
    words = line.split()
    if not HEADING_PLAIN.match(line) or len(words) > 8 or line[-1] in ".,;:":
        return False
    if NUMBERED.match(line):
        # "3.2 Timeline" yes; "14 Aug 02:13" (a table row) no
        return not re.search(r"\d", line.split(None, 1)[1])
    long_words = [w for w in words if len(w) > 3 and w[0].isalpha()]
    return bool(long_words) and sum(w[0].isupper() for w in long_words) / len(long_words) >= 0.75


@dataclass
class Section:
    heading: list[str]
    text: str
    page: int | None = None


@dataclass
class Chunk:
    id: str
    doc_id: str
    title: str
    heading: str
    page: int | None
    text: str
    ordinal: int
    meta: dict = field(default_factory=dict)

    def payload(self) -> dict:
        return {"doc_id": self.doc_id, "title": self.title, "heading": self.heading,
                "page": self.page, "text": self.text, "ordinal": self.ordinal}


def read_document(name: str, data: bytes) -> tuple[str, list[tuple[str, int | None]]]:
    """Returns (title, [(text, page)])."""
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "", i + 1) for i, p in enumerate(reader.pages)]
        title = (reader.metadata.title if reader.metadata and reader.metadata.title else "") or Path(name).stem
        return title.strip(), pages
    text = data.decode("utf-8", errors="replace")
    if suffix in (".html", ".htm"):
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
        text = re.sub(r"(?i)<h([1-6])[^>]*>(.*?)</h\1>", lambda m: "\n" + "#" * int(m.group(1)) + " " + m.group(2) + "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
    first = next((ln for ln in text.splitlines() if ln.strip()), Path(name).stem)
    title = HEADING_MD.match(first.strip()).group(2) if HEADING_MD.match(first.strip()) else Path(name).stem
    return title.strip(), [(text, None)]


def sections(pages: list[tuple[str, int | None]], markdown: bool) -> list[Section]:
    out: list[Section] = []
    path: list[str] = []
    buf: list[str] = []
    page_of_buf: int | None = None

    def flush():
        body = "\n".join(buf).strip()
        if body:
            out.append(Section(list(path), body, page_of_buf))
        buf.clear()

    for text, page in pages:
        for raw in text.splitlines():
            line = raw.strip()
            m = HEADING_MD.match(line) if markdown else None
            if m:
                flush()
                level = len(m.group(1))
                path[:] = path[:level - 1] + [m.group(2).strip()]
                page_of_buf = page
                continue
            if not markdown and looks_like_heading(line):
                flush()
                if NUMBERED.match(line):           # "3.2 Timeline" sits at level 2
                    level = line.split()[0].rstrip(".").count(".") + 1
                    path[:] = [h for h in path if NUMBERED.match(h)][:level - 1] + [line]
                else:                               # unnumbered: a sub-heading of the current numbered section
                    path[:] = [h for h in path if NUMBERED.match(h)] + [line]
                page_of_buf = page
                continue
            if not buf:
                page_of_buf = page
            buf.append(line)
    flush()
    return out


def _windows(words: list[str], size: int, overlap: int):
    if len(words) <= size:
        yield words
        return
    step = max(size - overlap, 1)
    for start in range(0, len(words), step):
        yield words[start:start + size]
        if start + size >= len(words):
            break


def chunk_document(name: str, data: bytes, size: int | None = None,
                   overlap: int | None = None) -> tuple[str, str, list[Chunk]]:
    """Returns (doc_id, title, chunks). doc_id is a content hash, so re-uploading
    the same file replaces it instead of duplicating it."""
    size = size or settings.chunk_words
    overlap = settings.chunk_overlap if overlap is None else overlap
    doc_id = hashlib.sha256(data).hexdigest()[:16]
    title, pages = read_document(name, data)
    markdown = Path(name).suffix.lower() in (".md", ".markdown", ".html", ".htm")
    chunks: list[Chunk] = []
    for sec in sections(pages, markdown):
        heading = " › ".join(h for h in sec.heading if h != title) or "Overview"
        words = re.sub(r"\s+", " ", sec.text).split(" ")
        for win in _windows(words, size, overlap):
            text = " ".join(win).strip()
            if len(text) < 25:
                continue
            n = len(chunks)
            chunks.append(Chunk(f"{doc_id}-{n}", doc_id, title, heading, sec.page, text, n))
    return doc_id, title, chunks
