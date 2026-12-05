"""HTTP layer. Run with:  uvicorn cybermind.app:app --reload"""
from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import settings
from .grounding import load_cache
from .llm import pick_backend
from .rag import ALLOWED, Engine

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Cybermind", docs_url="/api/schema", redoc_url=None)
engine = Engine(settings)
_ingest_lock = threading.Lock()
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# --- demo mode -------------------------------------------------------------
# The public deploy shares one index between every visitor and runs on a free
# box with a free LLM key, so: the sample reports are loaded at boot and can't
# be deleted, visitor uploads are capped (oldest evicted), and asks/uploads are
# rate-limited per IP.
seeded: set[str] = set()
visitor_docs: deque[str] = deque()
_hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def seed_files() -> list[Path]:
    return [f for d in filter(None, (x.strip() for x in settings.seed_dirs.split(",")))
            for f in sorted(Path(d).glob("*"))
            if f.suffix.lower() in ALLOWED and not f.stem.upper().startswith(("QUESTIONS", "README"))]


def _seed() -> None:
    # The Render build runs `python -m cybermind.prebuild`, which indexes these files and
    # pre-embeds their sentences, so on a cold start this is only a hash comparison.
    cache = settings.data_dir / "sentences.npz"
    if cache.exists():
        load_cache(cache)
    have = {d["doc_id"] for d in engine.store.documents()}
    for f in seed_files():
        data = f.read_bytes()
        doc_id = hashlib.sha256(data).hexdigest()[:16]
        if doc_id not in have:
            engine.ingest(f.name, data)
        seeded.add(doc_id)


if settings.seed_dirs:
    _seed()


def _client(req: Request) -> str:
    fwd = req.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (req.client.host if req.client else "?")


def _limit(req: Request, what: str, per_10min: int) -> None:
    if not settings.demo:
        return
    q, now = _hits[(_client(req), what)], time.monotonic()
    while q and now - q[0] > 600:
        q.popleft()
    if len(q) >= per_10min:
        raise HTTPException(429, "That's a lot of questions for a demo. Try again in a few minutes.")
    q.append(now)


class Question(BaseModel):
    q: str = Field(min_length=2, max_length=500)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    _, why = pick_backend()
    return {"ok": True, "chunks": engine.store.count(), "embedder": engine.embedder.name, "llm": why,
            "demo": settings.demo}


@app.get("/api/docs")
def docs():
    return [{**d, "locked": d["doc_id"] in seeded and settings.demo} for d in engine.store.documents()]


@app.post("/api/upload")
async def upload(request: Request, file: UploadFile = File(...)):
    _limit(request, "upload", 6)
    name = Path(file.filename or "upload.txt").name
    if not name.lower().endswith(ALLOWED):
        raise HTTPException(415, f"Use one of: {', '.join(ALLOWED)}")
    cap = (5 if settings.demo else settings.max_upload_mb) * 1024 * 1024
    data = await file.read(cap + 1)
    if len(data) > cap:
        raise HTTPException(413, f"Max {cap // 1024 // 1024} MB")

    def work():
        with _ingest_lock:
            out = engine.ingest(name, data)
            if settings.demo and out["doc_id"] not in seeded:
                if out["doc_id"] in visitor_docs:
                    visitor_docs.remove(out["doc_id"])
                visitor_docs.append(out["doc_id"])
                while len(visitor_docs) > settings.demo_max_uploads:
                    engine.store.delete_doc(visitor_docs.popleft())
            return out
    try:
        return await asyncio.to_thread(work)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete("/api/docs/{doc_id}")
def delete(doc_id: str):
    if settings.demo and doc_id in seeded:
        raise HTTPException(403, "The sample reports stay in the demo")
    n = engine.store.delete_doc(doc_id)
    if not n:
        raise HTTPException(404, "No such document")
    if doc_id in visitor_docs:
        visitor_docs.remove(doc_id)
    return {"deleted": n}


@app.post("/api/ask")
def ask(body: Question, request: Request):
    _limit(request, "ask", settings.demo_asks_per_10min)

    def events():
        try:
            for kind, val in engine.ask(body.q.strip()):
                yield f"event: {kind}\ndata: {json.dumps(val)}\n\n"
        except Exception as e:  # surface it to the UI instead of a dead stream
            yield f"event: error\ndata: {json.dumps(str(e))}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
