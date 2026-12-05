"""HTTP layer. Run with:  uvicorn cybermind.app:app --reload"""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import settings
from .llm import pick_backend
from .rag import ALLOWED, Engine

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Cybermind", docs_url="/api/schema", redoc_url=None)
engine = Engine(settings)
_ingest_lock = threading.Lock()
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class Question(BaseModel):
    q: str = Field(min_length=2, max_length=500)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    _, why = pick_backend()
    return {"ok": True, "chunks": engine.store.count(), "embedder": engine.embedder.name, "llm": why}


@app.get("/api/docs")
def docs():
    return engine.store.documents()


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    name = Path(file.filename or "upload.txt").name
    if not name.lower().endswith(ALLOWED):
        raise HTTPException(415, f"Use one of: {', '.join(ALLOWED)}")
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Max {settings.max_upload_mb} MB")

    def work():
        with _ingest_lock:
            return engine.ingest(name, data)
    try:
        return await asyncio.to_thread(work)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete("/api/docs/{doc_id}")
def delete(doc_id: str):
    n = engine.store.delete_doc(doc_id)
    if not n:
        raise HTTPException(404, "No such document")
    return {"deleted": n}


@app.post("/api/ask")
def ask(body: Question):
    def events():
        try:
            for kind, val in engine.ask(body.q.strip()):
                yield f"event: {kind}\ndata: {json.dumps(val)}\n\n"
        except Exception as e:  # surface it to the UI instead of a dead stream
            yield f"event: error\ndata: {json.dumps(str(e))}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
