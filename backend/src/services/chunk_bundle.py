"""Load ML's ordered JSONL / NumPy pair into the chunk cache within the caller's transaction."""
from hashlib import sha256
from pathlib import Path

import numpy as np
from ivi_ml.contracts import CatalogTable
from pydantic import BaseModel

from src.db.enrichment import read_records
from src.ports.embeddings import CardEmbedding, EmbeddingRepository
from src.services.embeddings import BATCH_SIZE, DIMENSIONS


class ChunkRecord(BaseModel):
    table: CatalogTable
    id: int
    part_key: str
    text_hash: str
    text: str


def import_chunk_bundle(metadata: Path, matrix: Path, model: str, cache: EmbeddingRepository) -> int:
    vectors = np.load(matrix, mmap_mode="r", allow_pickle=False)
    if not isinstance(vectors, np.ndarray) or vectors.ndim != 2 or vectors.shape[1] != DIMENSIONS:
        raise ValueError(f"{matrix.name}: нужна матрица (число чанков, {DIMENSIONS})")
    if vectors.dtype != np.float16:
        raise ValueError(f"{matrix.name}: ожидается float16")

    seen = set()
    batch = []
    for pos, row in enumerate(read_records(metadata, ChunkRecord)):
        if pos >= len(vectors):
            raise ValueError(f"{metadata.name}: больше строк, чем в матрице")
        digest = sha256(row.text.encode()).hexdigest()
        if row.text_hash != digest or row.part_key != digest[:16]:
            raise ValueError(f"{metadata.name}: неверный SHA-256 или part_key у чанка {pos + 1}")
        key = (row.table, row.id, row.part_key)
        if key in seen:
            raise ValueError(f"{metadata.name}: повтор ключа {key}")
        seen.add(key)
        vector = vectors[pos]
        if not np.isfinite(vector).all():
            raise ValueError(f"{matrix.name}: неконечный вектор в строке {pos + 1}")
        batch.append(CardEmbedding(row.table, row.id, row.text, digest, vector.tolist()))
        if len(batch) == BATCH_SIZE:
            cache.save_batch(model, batch, kind="chunk")
            batch = []
    if len(seen) != len(vectors):
        raise ValueError(f"{metadata.name}: меньше строк, чем в матрице")
    if batch:
        cache.save_batch(model, batch, kind="chunk")
    return len(seen)
