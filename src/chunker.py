"""Phase 2: Build 1-title-1-chunk embedding documents and Chroma-safe metadata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.config import PROCESSED_DIR

TITLES_CLEAN_PATH = PROCESSED_DIR / "titles_clean.json"
CHUNKS_PATH = PROCESSED_DIR / "chunks.json"

ALLOWED_SCALAR_TYPES = (str, int, float, bool)


def build_chunk_document(record: dict[str, Any]) -> str:
    """Build the single semantic document string for a title record."""
    base_text = str(record.get("search_text") or "").strip()
    if not base_text:
        raise ValueError(f"Missing search_text for title_id={record.get('title_id')!r}")

    vibe_parts: list[str] = []
    if record.get("mood"):
        vibe_parts.append(f"Mood: {', '.join(record['mood'])}.")
    if record.get("themes"):
        vibe_parts.append(f"Themes: {', '.join(record['themes'])}.")
    if record.get("intensity"):
        vibe_parts.append(f"Intensity: {record['intensity']}.")

    if not vibe_parts:
        return base_text
    return f"{base_text} {' '.join(vibe_parts)}"


def build_chunk_metadata(record: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Build flat ChromaDB-safe scalar metadata (no None or nested types)."""
    runtime = record.get("runtime_min")
    rating = record.get("rating")
    popularity = record.get("popularity")

    meta: dict[str, str | int | float | bool] = {
        "title_id": str(record["title_id"]),
        "title": str(record.get("title") or ""),
        "type": str(record.get("type") or ""),
        "language": str(record.get("language") or ""),
        "industry": str(record.get("industry") or ""),
        "release_year": int(record["release_year"]),
        "era": str(record.get("era") or ""),
        "runtime_min": float(runtime) if runtime is not None else -1.0,
        "certification_in": str(record.get("certification_in") or "Unknown"),
        "intensity": str(record.get("intensity") or ""),
        "free_to_watch": bool(record.get("free_to_watch", False)),
        "rating": float(rating) if rating is not None else -1.0,
        "popularity": float(popularity) if popularity is not None else 0.0,
    }

    for key, val in meta.items():
        if val is None or not isinstance(val, ALLOWED_SCALAR_TYPES):
            raise TypeError(f"Metadata field {key!r} has invalid type {type(val).__name__}")

    return meta


def create_chunks(titles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert cleaned title records into 1-title-1-chunk payloads."""
    chunks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for record in titles:
        tid = str(record["title_id"])
        if tid in seen_ids:
            raise ValueError(f"Duplicate title_id in chunking: {tid!r}")
        seen_ids.add(tid)

        chunks.append(
            {
                "id": tid,
                "document": build_chunk_document(record),
                "metadata": build_chunk_metadata(record),
            }
        )

    return chunks


def load_titles_and_save_chunks(
    titles_path: Path = TITLES_CLEAN_PATH,
    chunks_path: Path = CHUNKS_PATH,
) -> list[dict[str, Any]]:
    """Load cleaned titles, build chunks, and persist data/processed/chunks.json."""
    if not titles_path.exists():
        raise FileNotFoundError(f"Cleaned titles file not found: {titles_path}")

    titles = json.loads(titles_path.read_text(encoding="utf-8"))
    chunks = create_chunks(titles)
    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    chunks_path.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")
    return chunks


def main() -> None:
    chunks = load_titles_and_save_chunks()
    word_counts = [len(c["document"].split()) for c in chunks]
    char_counts = [len(c["document"]) for c in chunks]
    print(f"Chunks created: {len(chunks)}")
    print(f"Word count: min={min(word_counts)}, max={max(word_counts)}")
    print(f"Char count: min={min(char_counts)}, max={max(char_counts)}")
    print(f"Saved to: {CHUNKS_PATH}")


if __name__ == "__main__":
    main()
