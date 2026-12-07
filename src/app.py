"""FastAPI application entrypoint for Movie Buddy (Render 512 MB Free Tier ready)."""

from __future__ import annotations

import threading
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from src.config import EMBEDDING_MODEL, GROQ_MODEL, UI_DIR
from src.pipeline import MovieBuddyPipeline

app = FastAPI(
    title="Movie Buddy",
    description="Vibe-first, India-first grounded movie and series finder.",
    version="0.2.0",
)

_pipeline_lock = threading.Lock()
_pipeline: MovieBuddyPipeline | None = None


def get_pipeline() -> MovieBuddyPipeline:
    """Lazy-load FastEmbed, committed ChromaDB, and metadata once on the first request."""
    global _pipeline
    if _pipeline is None:
        with _pipeline_lock:
            if _pipeline is None:
                _pipeline = MovieBuddyPipeline()
    return _pipeline


class ChatRequest(BaseModel):
    query: str = ""


@app.get("/health")
def health() -> dict[str, str]:
    """Immediate healthcheck so Render binds 0.0.0.0:$PORT without waiting on model load."""
    return {
        "status": "ok",
        "service": "movie-buddy",
        "embedding_model": EMBEDDING_MODEL,
        "groq_model": GROQ_MODEL,
    }


@app.get("/")
def serve_ui() -> FileResponse:
    """Serve the Stitch Late-Night Cinema Ticket Booth UI."""
    return FileResponse(UI_DIR / "index.html")


@app.post("/api/chat")
def chat(payload: ChatRequest) -> JSONResponse:
    """Run Guard -> Retrieve -> Generate -> Verify -> Render for a user query."""
    pipeline = get_pipeline()
    result: dict[str, Any] = pipeline.ask(payload.query)
    return JSONResponse(content=result)
