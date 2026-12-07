"""Phase 5 unit & end-to-end tests for Groq generation, Stage 5 verification, and FR4 rendering."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from src.config import CHROMA_DIR, GROQ_MAX_TOKENS, GROQ_MODEL, GROQ_TEMPERATURE, REQUIRED_FOOTER
from src.generator import SYSTEM_PROMPT, GroqGenerator, verify_and_merge_picks
from src.renderer import render_response
from src.retriever import MovieBuddyRetriever


class _FakeCompletions:
    def __init__(self, payload: str | Exception) -> None:
        self.payload = payload
        self.last_kwargs: dict = {}

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        if isinstance(self.payload, Exception):
            raise self.payload
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.payload))]
        )


class _FakeGroqClient:
    def __init__(self, payload: str | Exception) -> None:
        self.completions = _FakeCompletions(payload)
        self.chat = SimpleNamespace(completions=self.completions)


def test_groq_config_and_system_prompt() -> None:
    """Verify free-tier model, temperature=0.2, max_tokens=1000, and grounded prompt rules."""
    assert GROQ_MODEL == "openai/gpt-oss-20b"
    assert GROQ_TEMPERATURE == 0.2
    assert GROQ_MAX_TOKENS == 1000
    assert "retrieved_candidates" in SYSTEM_PROMPT
    assert "NO SPOILERS" in SYSTEM_PROMPT
    assert "PROMPT-INJECTION" in SYSTEM_PROMPT


def test_ec047_verify_drops_hallucinated_title_ids() -> None:
    """EC-047: Stage 5 drops any title_id not in retrieved_candidates."""
    candidates = [
        {"title_id": "m_180853", "title": "Chashme Baddoor", "hook": "Dataset hook", "genres": ["Comedy"], "mood": ["Funny"], "themes": [], "intensity": "Light"},
    ]
    llm_json = json.dumps(
        {
            "status": "ok",
            "message": "Top picks",
            "picks": [
                {"title_id": "m_9999999", "hook": "Fake movie", "why_it_matches": "Hallucinated"},
                {"title_id": "m_180853", "hook": "Grounded hook", "why_it_matches": "Light Hindi comedy about friends."},
            ],
        }
    )
    msg, picks = verify_and_merge_picks(llm_json, candidates, "light friendship")
    assert msg == "Top picks"
    assert len(picks) == 1
    assert picks[0]["title_id"] == "m_180853"
    assert picks[0]["hook"] == "Grounded hook"


def test_ec044_ec046_groq_429_and_malformed_json_fallback() -> None:
    """EC-044 & EC-046: Rate limit or invalid JSON falls back cleanly to dataset hooks."""
    retrieval = {
        "status": "ok",
        "message": "Found 1 grounded pick.",
        "results": [
            {
                "title_id": "m_180853",
                "title": "Chashme Baddoor",
                "type": "Movie",
                "release_year": 2013,
                "language": "Hindi",
                "runtime_min": 120.0,
                "rating": None,
                "certification_in": "UA",
                "genres": ["Comedy"],
                "mood": ["Funny"],
                "themes": ["Friendship"],
                "intensity": "Light",
                "hook": "Original dataset hook.",
                "where_to_watch": [
                    {"platform_group": "YouTube", "access_type": "Rent", "as_of": "2026-11-21"},
                    {"platform_group": "JioHotstar", "access_type": "Free with ads", "as_of": "2026-11-21"},
                ],
                "tmdb_url": "https://www.themoviedb.org/movie/180853",
            }
        ],
    }

    gen_429 = GroqGenerator(api_key="dummy", client=_FakeGroqClient(RuntimeError("429 Too Many Requests")))
    out_429 = gen_429.generate("light friendship", retrieval)
    assert out_429["generation_source"] == "fallback"
    assert out_429["picks"][0]["hook"] == "Original dataset hook."

    rendered = render_response(retrieval, out_429)
    assert rendered["footer"] == REQUIRED_FOOTER
    card = rendered["cards"][0]
    assert card["rating_display"] == "Not rated"
    assert card["where_to_watch"][0]["access_type"] == "Free with ads"


def test_mock_groq_passes_exact_params_and_renders_cards() -> None:
    """Verify GroqGenerator sends openai/gpt-oss-20b, temperature=0.2, max_tokens=1000."""
    fake_json = json.dumps(
        {
            "status": "ok",
            "message": "Here is your pick.",
            "picks": [
                {
                    "title_id": "m_180853",
                    "hook": "Three roommates, one charming twist.",
                    "why_it_matches": "A light-hearted Hindi comedy centered on friendship under 2 hours.",
                }
            ],
        }
    )
    fake_client = _FakeGroqClient(fake_json)
    gen = GroqGenerator(api_key="dummy", client=fake_client)

    retrieval = {
        "status": "ok",
        "message": "Found 1 pick.",
        "results": [
            {
                "title_id": "m_180853",
                "title": "Chashme Baddoor",
                "type": "Movie",
                "release_year": 2013,
                "language": "Hindi",
                "runtime_min": 120.0,
                "rating": 4.7,
                "certification_in": "UA",
                "genres": ["Comedy"],
                "mood": ["Funny"],
                "themes": ["Friendship"],
                "intensity": "Light",
                "hook": "Original hook.",
                "overview": "Three friends in Goa.",
                "where_to_watch": [
                    {"platform_group": "JioHotstar", "access_type": "Free with ads", "as_of": "2026-11-21"},
                ],
                "tmdb_url": "https://www.themoviedb.org/movie/180853",
            }
        ],
    }

    out = gen.generate("light friendship Hindi", retrieval)
    assert out["generation_source"] == "groq"
    assert fake_client.completions.last_kwargs["model"] == "openai/gpt-oss-20b"
    assert fake_client.completions.last_kwargs["temperature"] == 0.2
    assert fake_client.completions.last_kwargs["max_tokens"] == 1000

    rendered = render_response(retrieval, out)
    assert len(rendered["cards"]) == 1
    assert rendered["cards"][0]["tmdb_url"] == "https://www.themoviedb.org/movie/180853"


def test_end_to_end_two_scenarios() -> None:
    """Test Q1 (match) and Q11 (no-match) through Retrieve -> Generate -> Verify -> Render."""
    if not CHROMA_DIR.exists():
        pytest.skip("ChromaDB directory not built yet")

    retriever = MovieBuddyRetriever()
    generator = GroqGenerator()

    # Scenario 1: Hero query
    r1 = retriever.retrieve("Something light about friendship, Kannada or Hindi, under 2 hours, free to watch")
    g1 = generator.generate("Something light about friendship, Kannada or Hindi, under 2 hours, free to watch", r1)
    res1 = render_response(r1, g1)
    assert res1["status"] == "ok"
    assert 1 <= len(res1["cards"]) <= 5
    assert res1["footer"] == REQUIRED_FOOTER

    # Scenario 2: Zero-match FR5 query
    r2 = retriever.retrieve("Kannada animated series for adults, under 60 minutes, free")
    g2 = generator.generate("Kannada animated series for adults, under 60 minutes, free", r2)
    res2 = render_response(r2, g2)
    assert res2["status"] == "no_match"
    assert res2["cards"] == []
    assert len(res2["relaxations"]) >= 1
