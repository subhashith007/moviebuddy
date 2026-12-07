"""Phase 3 smoke tests for local FastEmbed + persistent ChromaDB in data/chroma/."""

from __future__ import annotations

import pytest

from src.config import CHROMA_COLLECTION, CHROMA_DIR
from src.embedder import get_embedding_model, load_chroma_collection


@pytest.fixture(scope="module")
def chroma_collection():
    if not CHROMA_DIR.exists():
        pytest.skip("ChromaDB directory not built yet")
    return load_chroma_collection(chroma_dir=CHROMA_DIR, collection_name=CHROMA_COLLECTION)


def test_chroma_persisted_count_and_metadata(chroma_collection) -> None:
    """Verify persisted ChromaDB collection has 3,000 vectors with intact metadata."""
    assert CHROMA_DIR.exists()
    assert (CHROMA_DIR / "chroma.sqlite3").exists()
    assert chroma_collection.count() == 3000

    res = chroma_collection.get(ids=["m_1726"], include=["embeddings", "metadatas", "documents"])
    assert res["ids"] == ["m_1726"]
    assert len(res["embeddings"]) == 1
    assert len(res["embeddings"][0]) == 384
    meta = res["metadatas"][0]
    assert meta["title"] == "Iron Man"
    assert meta["language"] == "English"
    assert meta["certification_in"] == "UA"


def test_chroma_vibe_query_and_more_like_lookup(chroma_collection) -> None:
    """Verify semantic vibe search and anchor-vector 'More like' query work locally on CPU."""
    model = get_embedding_model()
    query_vec = next(model.embed(["light heartwarming story about friendship"])).tolist()

    vibe_res = chroma_collection.query(
        query_embeddings=[query_vec],
        n_results=5,
        include=["metadatas", "distances"],
    )
    assert len(vibe_res["ids"][0]) == 5
    assert all(meta["title_id"] for meta in vibe_res["metadatas"][0])

    anchor = chroma_collection.get(ids=["m_1726"], include=["embeddings"])
    anchor_vec = list(anchor["embeddings"][0])
    more_like_res = chroma_collection.query(
        query_embeddings=[anchor_vec],
        n_results=6,
        include=["metadatas"],
    )
    returned_ids = more_like_res["ids"][0]
    assert "m_1726" in returned_ids
    assert len([tid for tid in returned_ids if tid != "m_1726"]) >= 5
