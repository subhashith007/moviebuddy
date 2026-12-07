"""Phase 3: Local CPU FastEmbed (BAAI/bge-small-en-v1.5) + persistent ChromaDB."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import chromadb
from fastembed import TextEmbedding

from src.chunker import CHUNKS_PATH
from src.config import CHROMA_COLLECTION, CHROMA_DIR, EMBEDDING_MODEL


def get_embedding_model(model_name: str = EMBEDDING_MODEL) -> TextEmbedding:
    """Initialize local CPU ONNX FastEmbed model (no PyTorch, no API key)."""
    return TextEmbedding(model_name=model_name)


def load_chroma_collection(
    chroma_dir: Path = CHROMA_DIR,
    collection_name: str = CHROMA_COLLECTION,
) -> chromadb.Collection:
    """Open an existing persistent ChromaDB collection from disk."""
    client = chromadb.PersistentClient(path=str(chroma_dir))
    return client.get_collection(name=collection_name)


def build_chroma_index(
    chunks_path: Path = CHUNKS_PATH,
    chroma_dir: Path = CHROMA_DIR,
    collection_name: str = CHROMA_COLLECTION,
    batch_size: int = 64,
    reset: bool = True,
) -> dict[str, Any]:
    """Embed all chunks with FastEmbed and persist vectors + metadata to ChromaDB."""
    if not chunks_path.exists():
        raise FileNotFoundError(f"Chunks file not found: {chunks_path}")

    chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    if not chunks:
        raise ValueError("Chunks list is empty; cannot build ChromaDB index.")

    chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(chroma_dir))

    if reset:
        existing_names = {c.name for c in client.list_collections()}
        if collection_name in existing_names:
            client.delete_collection(name=collection_name)

    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )

    t0 = time.perf_counter()
    model = get_embedding_model()
    embedding_dim = 0

    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        ids = [item["id"] for item in batch]
        docs = [item["document"] for item in batch]
        metas = [item["metadata"] for item in batch]

        vectors = [vec.tolist() for vec in model.embed(docs, batch_size=batch_size)]
        if vectors and embedding_dim == 0:
            embedding_dim = len(vectors[0])

        collection.upsert(
            ids=ids,
            embeddings=vectors,
            documents=docs,
            metadatas=metas,
        )

    elapsed_sec = round(time.perf_counter() - t0, 2)
    return {
        "count": collection.count(),
        "embedding_dim": embedding_dim,
        "collection_name": collection_name,
        "chroma_dir": str(chroma_dir),
        "elapsed_sec": elapsed_sec,
    }


def main() -> None:
    stats = build_chroma_index()
    print(f"ChromaDB collection '{stats['collection_name']}' built at: {stats['chroma_dir']}")
    print(f"Total vectors stored: {stats['count']} (dim={stats['embedding_dim']}) in {stats['elapsed_sec']}s")


if __name__ == "__main__":
    main()
