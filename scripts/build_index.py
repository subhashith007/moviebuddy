"""Reproducible offline build CLI: Phase 1 (ingest) -> Phase 2 (chunk) -> Phase 3 (ChromaDB)."""

from __future__ import annotations

from src.chunker import load_titles_and_save_chunks
from src.embedder import build_chroma_index
from src.ingest import load_and_clean, save_processed_data


def main() -> None:
    print("[1/3] Loading and cleaning Excel workbook...")
    dataset = load_and_clean()
    save_processed_data(dataset)
    print(f"      Titles: {dataset['summary']['titles_count']}, Where to watch: {dataset['summary']['where_to_watch_count']}")

    print("[2/3] Building 1-title-1-chunk documents...")
    chunks = load_titles_and_save_chunks()
    print(f"      Chunks saved: {len(chunks)}")

    print("[3/3] Embedding with FastEmbed (BAAI/bge-small-en-v1.5) and persisting ChromaDB...")
    stats = build_chroma_index()
    print(f"      Stored {stats['count']} vectors (dim={stats['embedding_dim']}) in {stats['chroma_dir']} ({stats['elapsed_sec']}s)")


if __name__ == "__main__":
    main()
