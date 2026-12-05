from collections.abc import Iterator

from psycopg import Connection

from src.ports.embeddings import CardEmbedding


class PostgresEmbeddingRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def lock_catalog(self, model_key: str) -> None:
        self.connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (model_key,))
        self.connection.execute("LOCK TABLE catalog_item IN SHARE MODE")

    def cached(self, model_key: str) -> Iterator[tuple[str, int, str, list[float]]]:
        with self.connection.cursor(name="catalog_vectors") as cur:
            cur.execute("""
                SELECT catalog_table, catalog_id, text_hash, embedding::real[] FROM content_embeddings
                WHERE model_key = %s AND kind = 'catalog' AND part_key = 'card'
            """, (model_key,))
            cur.itersize = 32
            yield from cur

    def save_batch(self, model_key: str, batch: list[CardEmbedding]) -> None:
        with self.connection.cursor() as cur:
            cur.executemany("""
                INSERT INTO content_fragments (catalog_table, catalog_id, kind, part_key, body)
                VALUES (%s, %s, 'catalog', 'card', %s) ON CONFLICT (catalog_table, catalog_id, kind, part_key)
                DO UPDATE SET body = excluded.body
            """, [(row.table, row.item_id, row.text) for row in batch])
            cur.executemany("""
                INSERT INTO content_embeddings (catalog_table, catalog_id, model_key, kind, part_key, text_hash, embedding)
                VALUES (%s, %s, %s, 'catalog', 'card', %s, %s::real[]::vector)
                ON CONFLICT (catalog_table, catalog_id, model_key, kind, part_key)
                DO UPDATE SET text_hash = excluded.text_hash, embedding = excluded.embedding
            """, [(row.table, row.item_id, model_key, row.text_hash, row.vector) for row in batch])
