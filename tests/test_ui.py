"""Phase 7 tests for UI/index.html and FastAPI /, /api/chat routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.app import app
from src.config import REQUIRED_FOOTER, UI_DIR


def test_ui_index_html_exists_and_has_required_elements() -> None:
    """Verify UI/index.html contains welcome, 4 example prompts, chat input, and TMDB footer."""
    index_path = UI_DIR / "index.html"
    assert index_path.exists()
    html = index_path.read_text(encoding="utf-8")
    normalized = " ".join(html.split())
    assert REQUIRED_FOOTER in normalized
    assert html.count("prompt-card") >= 4
    assert 'id="vibe-input"' in html
    assert "/api/chat" in html


def test_ui_root_and_chat_endpoint() -> None:
    """Verify GET / serves UI/index.html and POST /api/chat returns grounded response."""
    with TestClient(app) as client:
        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "Movie Buddy" in root_res.text

        chat_res = client.post(
            "/api/chat",
            json={"query": "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"},
        )
        assert chat_res.status_code == 200
        data = chat_res.json()
        assert data["status"] == "ok"
        assert 1 <= len(data["cards"]) <= 5
        assert data["footer"] == REQUIRED_FOOTER
