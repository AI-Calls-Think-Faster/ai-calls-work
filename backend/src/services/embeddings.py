import logging
from hashlib import sha256

import numpy as np
from ivi_ml.catalog import CatalogItem
from ivi_ml.retrieval import ChunkIndex, catalog_chunks

from src.ports.embeddings import CardEmbedding, EmbeddingKind, EmbeddingRepository, TextEncoder

DIMENSIONS = 1024
BATCH_SIZE = 32
MAX_STARTUP_CHUNK_ENCODINGS = 500
logger = logging.getLogger(__name__)


class ChunkCacheMismatch(Exception):
    """The supplied catalog and vector bundle need to be reconciled before F2 can run."""


def _load_vectors(items: list[CatalogItem], texts: list[str], owners: np.ndarray,
                  encoder: TextEncoder, cache: EmbeddingRepository, kind: EmbeddingKind) -> np.ndarray:
    hashes = [sha256(text.encode()).hexdigest() for text in texts]
    missing = {(items[owner].table, items[owner].id, digest): pos
               for pos, (owner, digest) in enumerate(zip(owners, hashes, strict=True))}
    vectors = np.empty((len(texts), DIMENSIONS), dtype=np.float32)
    for table, item_id, digest, vector in cache.cached(encoder.model_name, kind=kind):
        pos = missing.pop((table, item_id, digest), None)
        if pos is not None:
            vectors[pos] = vector

    logger.info("Векторы %s, модель %s: всего %d, из кэша %d, для кодирования %d",
                kind, encoder.model_name, len(texts), len(texts) - len(missing), len(missing))
    if kind == "chunk" and len(missing) > MAX_STARTUP_CHUNK_ENCODINGS:
        raise ChunkCacheMismatch(
            f"{encoder.model_name}: отсутствует {len(missing)} чанков, предел {MAX_STARTUP_CHUNK_ENCODINGS}"
        )
    remaining = list(missing.values())
    for start in range(0, len(remaining), BATCH_SIZE):
        positions = remaining[start:start + BATCH_SIZE]
        encoded = encoder.encode([texts[pos] for pos in positions])
        if encoded.shape != (len(positions), DIMENSIONS) or not np.isfinite(encoded).all():
            raise ValueError(f"Модель должна возвращать конечные векторы размерности {DIMENSIONS}")
        vectors[positions] = encoded
        batch = []
        for pos in positions:
            item = items[owners[pos]]
            batch.append(CardEmbedding(item.table, item.id, texts[pos], hashes[pos], vectors[pos].tolist()))
        cache.save_batch(encoder.model_name, batch, kind=kind)
    logger.info("Индекс %s собран: %d векторов, докодировано %d", kind, len(texts), len(remaining))
    return vectors


def catalog_vectors(items: list[CatalogItem], encoder: TextEncoder, cache: EmbeddingRepository) -> np.ndarray:
    texts = [item.doc_text() for item in items]
    return _load_vectors(items, texts, np.arange(len(items)), encoder, cache, "catalog")


def chunk_vectors(items: list[CatalogItem], encoder: TextEncoder, cache: EmbeddingRepository) -> ChunkIndex:
    texts, owners = catalog_chunks(items)
    vectors = _load_vectors(items, texts, owners, encoder, cache, "chunk")
    return ChunkIndex(vectors, owners)
