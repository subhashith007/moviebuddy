"""FastAPI application entrypoint for Movie Buddy."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from src.config import EMBEDDING_MODEL, GROQ_MODEL, UI_DIR
from src.pipeline import MovieBuddyPipeline


class ChatRequest(BaseModel):
    query: str = ""


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load FastEmbed, ChromaDB, and Clean Metadata Store once at startup (EC-054)."""
    app.state.pipeline = MovieBuddyPipeline()
    yield


app = FastAPI(
    title="Movie Buddy",
    description="Vibe-first, India-first grounded movie and series finder.",
    version="0.2.0",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> dict[str, str]:
    """Return service health and active free-tier model configuration."""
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
def chat(payload: ChatRequest, request: Request) -> JSONResponse:
    """Run Guard -> Retrieve -> Generate -> Verify -> Render for a user query."""
    pipeline: MovieBuddyPipeline = request.app.state.pipeline
    result: dict[str, Any] = pipeline.ask(payload.query)
    return JSONResponse(content=result)
