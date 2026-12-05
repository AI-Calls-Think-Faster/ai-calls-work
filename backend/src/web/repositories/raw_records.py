from psycopg import Connection
from psycopg.types.json import Jsonb

from src.ports.enrichment import RawRecord


class PostgresRawRecordRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save(self, row: RawRecord, source: str) -> None:
        self.connection.execute("""
            INSERT INTO content_raw (catalog_table, catalog_id, source, payload, source_url)
            VALUES (%s, %s, %s, %s, %s) ON CONFLICT (catalog_table, catalog_id, source) DO UPDATE
            SET payload = excluded.payload, source_url = excluded.source_url, updated_at = now()
            WHERE (content_raw.payload, content_raw.source_url) IS DISTINCT FROM (excluded.payload, excluded.source_url)
        """, (row.content_type, row.id, source, Jsonb(row.payload), str(row.url) if row.url else None))
