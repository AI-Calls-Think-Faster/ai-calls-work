from psycopg import Connection

from src.db.enrichment import Document, RawRecord
from src.web.repositories.raw_records import PostgresRawRecordRepository


class PostgresDocumentRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.raw_records = PostgresRawRecordRepository(connection)

    def save(self, doc: Document) -> None:
        snapshot = RawRecord(content_type=doc.table, id=doc.id, url=doc.source_url, payload=doc.model_dump(mode="json"))
        self.raw_records.save(snapshot, "elisey")
        self.connection.execute("""
            INSERT INTO content_fragments (catalog_table, catalog_id, kind, part_key, body, source_url)
            VALUES (%s, %s, 'description', 'elisey', %s, %s)
            ON CONFLICT (catalog_table, catalog_id, kind, part_key) DO UPDATE
            SET body = excluded.body, source_url = excluded.source_url
        """, (doc.table, doc.id, doc.description, str(doc.source_url)))
        if doc.kp_id is not None:
            self.connection.execute("""
                INSERT INTO content_external_ids (catalog_table, catalog_id, source, external_id, url)
                VALUES (%s, %s, 'kinopoisk', %s, %s) ON CONFLICT DO NOTHING
            """, (doc.table, doc.id, str(doc.kp_id), f"https://www.kinopoisk.ru/film/{doc.kp_id}/"))
