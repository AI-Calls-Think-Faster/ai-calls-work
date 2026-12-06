from collections.abc import Iterator

from psycopg import Connection

from src.ports.embeddings import CardEmbedding, EmbeddingKind


class PostgresEmbeddingRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def lock_catalog(self, model_key: str) -> None:
        self.connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (model_key,))
        self.connection.execute("LOCK TABLE catalog_item IN SHARE MODE")

    def cached(self, model_key: str, *, kind: EmbeddingKind = "catalog") -> Iterator[tuple[str, int, str, list[float]]]:
        with self.connection.cursor(name="catalog_vectors", binary=True) as cur:
            cur.execute("""
                SELECT catalog_table, catalog_id, text_hash, embedding::real[] FROM content_embeddings
                WHERE model_key = %s AND kind = %s AND (kind = 'chunk' OR part_key = 'card')
            """, (model_key, kind))
            cur.itersize = 32
            yield from cur

    def save_batch(self, model_key: str, batch: list[CardEmbedding], *, kind: EmbeddingKind = "catalog") -> None:
        keyed_rows = [(r, r.text_hash[:16] if kind == "chunk" else "card") for r in batch]
        with self.connection.cursor() as cur:
            cur.executemany("""
                INSERT INTO content_fragments (catalog_table, catalog_id, kind, part_key, body)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (catalog_table, catalog_id, kind, part_key) DO UPDATE SET body = excluded.body
                WHERE excluded.kind = 'catalog' OR content_fragments.body = excluded.body
            """, [(r.table, r.item_id, kind, part, r.text) for r, part in keyed_rows])
            if cur.rowcount != len(batch):
                raise ValueError("Коллизия ключа чанка: для того же префикса SHA-256 сохранён другой текст")
            cur.executemany("""
                INSERT INTO content_embeddings (catalog_table, catalog_id, model_key, kind, part_key, text_hash, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s::real[]::vector)
                ON CONFLICT (catalog_table, catalog_id, model_key, kind, part_key)
                DO UPDATE SET text_hash = excluded.text_hash, embedding = excluded.embedding
                WHERE content_embeddings.text_hash IS DISTINCT FROM excluded.text_hash
                   OR content_embeddings.embedding IS DISTINCT FROM excluded.embedding
            """, [(r.table, r.item_id, model_key, kind, part, r.text_hash, r.vector) for r, part in keyed_rows])
