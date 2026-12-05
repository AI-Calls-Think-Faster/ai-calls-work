from hashlib import sha256

import numpy as np
from ivi_ml.catalog import CatalogItem

from src.ports.embeddings import CardEmbedding, EmbeddingRepository, TextEncoder

DIMENSIONS = 1024
BATCH_SIZE = 32


def catalog_vectors(items: list[CatalogItem], encoder: TextEncoder, cache: EmbeddingRepository) -> np.ndarray:
    texts = [item.doc_text() for item in items]
    hashes = [sha256(text.encode()).hexdigest() for text in texts]
    positions = {(item.table, item.id): pos for pos, item in enumerate(items)}
    vectors = np.empty((len(items), DIMENSIONS), dtype=np.float32)
    found: set[int] = set()
    for table, item_id, digest, vector in cache.cached(encoder.model_name):
        pos = positions.get((table, item_id))
        if pos is not None and digest == hashes[pos]:
            found.add(pos)
            vectors[pos] = vector

    missing = [pos for pos in range(len(items)) if pos not in found]
    for start in range(0, len(missing), BATCH_SIZE):
        batch = missing[start:start + BATCH_SIZE]
        encoded = encoder.encode([texts[pos] for pos in batch])
        if encoded.shape != (len(batch), DIMENSIONS):
            raise ValueError(f"Модель должна возвращать векторы размерности {DIMENSIONS}")
        vectors[batch] = encoded
        cache.save_batch(encoder.model_name, [
            CardEmbedding(items[pos].table, items[pos].id, texts[pos], hashes[pos], vectors[pos].tolist())
            for pos in batch
        ])
    return vectors
