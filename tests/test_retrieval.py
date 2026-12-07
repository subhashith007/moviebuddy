"""Phase 4 unit & integration tests for deterministic query parsing and hybrid retrieval."""

from __future__ import annotations

import pytest

from src.config import CHROMA_DIR
from src.query_parser import parse_query
from src.retriever import MovieBuddyRetriever


@pytest.fixture(scope="module")
def retriever() -> MovieBuddyRetriever:
    if not CHROMA_DIR.exists():
        pytest.skip("ChromaDB directory not built yet")
    return MovieBuddyRetriever()


def test_query_parser_filters_and_more_like() -> None:
    """Verify FR2/FR3 deterministic parsing for languages, runtime, free, and more-like."""
    q1 = parse_query("Something light about friendship, Kannada or Hindi, under 2 hours, free to watch")
    assert q1.languages == ["Hindi", "Kannada"]
    assert q1.intensity == "Light"
    assert q1.max_runtime_min == 120.0
    assert q1.free_only is True

    q9 = parse_query("Something like 3 Idiots, but in Kannada")
    assert q9.more_like_title == "3 Idiots"
    assert q9.languages == ["Kannada"]


def test_retrieval_hero_query_respects_all_filters(retriever: MovieBuddyRetriever) -> None:
    """Q1: Light Kannada/Hindi under 2h free-to-watch returns strictly grounded matching picks."""
    out = retriever.retrieve("Something light about friendship, Kannada or Hindi, under 2 hours, free to watch")
    assert out["status"] == "ok"
    assert 1 <= len(out["results"]) <= 5
    for rec in out["results"]:
        assert rec["language"] in {"Kannada", "Hindi"}
        assert rec["intensity"] == "Light"
        assert rec["runtime_min"] is not None and rec["runtime_min"] <= 120.0
        assert rec["free_to_watch"] is True
        assert "similarity_score" in rec


def test_retrieval_more_like_and_out_of_dataset(retriever: MovieBuddyRetriever) -> None:
    """More-like excludes anchor, respects extra filters, and flags missing titles honestly."""
    out = retriever.retrieve("More like Iron Man, under 130 minutes")
    assert out["status"] == "ok"
    assert out["anchor_title"] == "Iron Man"
    ids = [r["title_id"] for r in out["results"]]
    assert "m_1726" not in ids
    assert all(r["runtime_min"] is not None and r["runtime_min"] <= 130.0 for r in out["results"])

    missing = retriever.retrieve("More like Totally Nonexistent Movie XYZ 999")
    assert missing["status"] == "not_in_dataset"
    assert missing["results"] == []


def test_retrieval_zero_match_fr5_relaxation(retriever: MovieBuddyRetriever) -> None:
    """Q11 & Q12: Zero-match queries return 0 results and exact dataset unlock counts."""
    q11 = retriever.retrieve("Kannada animated series for adults, under 60 minutes, free")
    assert q11["status"] == "no_match"
    assert q11["results"] == []
    assert len(q11["relaxations"]) >= 1
    assert all(r["unlocked_count"] > 0 for r in q11["relaxations"])

    q12 = retriever.retrieve("Malayalam horror from 1950, free to watch")
    assert q12["status"] == "no_match"
    assert q12["results"] == []
    assert len(q12["relaxations"]) >= 1
