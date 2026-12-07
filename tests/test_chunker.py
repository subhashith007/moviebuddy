"""Phase 2 unit tests for 1-title-1-chunk generation and Chroma-safe metadata."""

from __future__ import annotations

from pathlib import Path

from src.chunker import ALLOWED_SCALAR_TYPES, CHUNKS_PATH, TITLES_CLEAN_PATH, load_titles_and_save_chunks


def test_chunks_count_uniqueness_and_schema(tmp_path: Path) -> None:
    """Verify 3,000 unique chunks, non-empty documents, and scalar-only metadata."""
    out_path = tmp_path / "chunks.json"
    chunks = load_titles_and_save_chunks(titles_path=TITLES_CLEAN_PATH, chunks_path=out_path)

    assert out_path.exists()
    assert len(chunks) == 3000

    ids = [c["id"] for c in chunks]
    assert len(set(ids)) == 3000

    for chunk in chunks:
        doc = chunk["document"]
        assert isinstance(doc, str) and len(doc.strip()) > 0
        # Ensure every document fits comfortably inside BAAI/bge-small-en-v1.5 512-token limit
        assert len(doc.split()) <= 250

        meta = chunk["metadata"]
        assert meta["title_id"] == chunk["id"]
        for val in meta.values():
            assert val is not None
            assert isinstance(val, ALLOWED_SCALAR_TYPES)


def test_chunks_sentinel_values_for_missing_numerics() -> None:
    """Verify missing runtime_min and rating map to -1.0 sentinel in Chroma metadata."""
    chunks = load_titles_and_save_chunks(titles_path=TITLES_CLEAN_PATH, chunks_path=CHUNKS_PATH)
    null_runtime_chunks = [c for c in chunks if c["metadata"]["runtime_min"] == -1.0]
    null_rating_chunks = [c for c in chunks if c["metadata"]["rating"] == -1.0]
    unknown_cert_chunks = [c for c in chunks if c["metadata"]["certification_in"] == "Unknown"]

    assert len(null_runtime_chunks) == 285
    assert len(null_rating_chunks) == 14
    assert len(unknown_cert_chunks) == 1226
