"""Persistent card vectors in catalog order, shared by seed and API startup."""
from hashlib import sha256

import numpy as np
from psycopg import Connection

from ivi_ml.catalog import CatalogItem
from ivi_ml.retrieval import Embedder

DIMENSIONS = 1024
BATCH_SIZE = 32


def catalog_vectors(conn: Connection, items: list[CatalogItem], model: Embedder) -> np.ndarray:
    hashes = [sha256(item.doc_text().encode()).hexdigest() for item in items]
    positions = {(item.table, item.id): pos for pos, item in enumerate(items)}
    vectors = np.empty((len(items), DIMENSIONS), dtype=np.float32)
    found: set[int] = set()
    with conn.cursor(name="catalog_vectors") as cur:
        cur.execute("""
            SELECT catalog_table, catalog_id, text_hash, embedding::real[] FROM content_embeddings
            WHERE model_key = %s AND kind = 'catalog' AND part_key = 'card'
        """, (model.model_name,))
        cur.itersize = BATCH_SIZE
        for table, item_id, digest, vector in cur:
            pos = positions.get((table, item_id))
            if pos is not None and digest == hashes[pos]:
                vectors[pos] = vector
                found.add(pos)
    missing = [pos for pos in range(len(items)) if pos not in found]
    for start in range(0, len(missing), BATCH_SIZE):
        batch = missing[start:start + BATCH_SIZE]
        encoded = model.encode([items[pos].doc_text() for pos in batch])
        if encoded.shape != (len(batch), DIMENSIONS):
            raise ValueError(f"Модель должна возвращать векторы размерности {DIMENSIONS}")
        vectors[batch] = encoded
        save_batch(conn, model.model_name, [(items[pos], hashes[pos], vectors[pos]) for pos in batch])
    return vectors


def save_batch(conn: Connection, model_key: str, batch: list[tuple[CatalogItem, str, np.ndarray]]) -> None:
    with conn.cursor() as cur:
        cur.executemany("""
            INSERT INTO content_fragments (catalog_table, catalog_id, kind, part_key, body)
            VALUES (%s, %s, 'catalog', 'card', %s) ON CONFLICT (catalog_table, catalog_id, kind, part_key)
            DO UPDATE SET body = excluded.body
        """, [(item.table, item.id, item.doc_text()) for item, _, _ in batch])
        cur.executemany("""
            INSERT INTO content_embeddings (catalog_table, catalog_id, model_key, kind, part_key, text_hash, embedding)
            VALUES (%s, %s, %s, 'catalog', 'card', %s, %s::real[]::vector)
            ON CONFLICT (catalog_table, catalog_id, model_key, kind, part_key)
            DO UPDATE SET text_hash = excluded.text_hash, embedding = excluded.embedding
        """, [(item.table, item.id, model_key, digest, vector.tolist()) for item, digest, vector in batch])
