"""Phase 0 setup and healthcheck tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.app import app
from src.config import BASE_DIR, EMBEDDING_MODEL


def test_health_endpoint() -> None:
    """GET /health returns 200 OK with expected service metadata."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "movie-buddy"
    assert payload["embedding_model"] == EMBEDDING_MODEL


def test_gitignore_hides_env() -> None:
    """Verify .gitignore explicitly ignores .env secrets."""
    gitignore_path = Path(BASE_DIR) / ".gitignore"
    assert gitignore_path.exists()
    lines = {line.strip() for line in gitignore_path.read_text(encoding="utf-8").splitlines()}
    assert ".env" in lines
    assert ".venv/" in lines
