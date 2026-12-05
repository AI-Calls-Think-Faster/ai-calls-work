from psycopg import Connection

from src.ports.enrichment import Document


class PostgresDocumentRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save(self, doc: Document) -> None:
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

    def descriptions(self) -> dict[str, str]:
        """Описания Иви из обогащения: «таблица:id» → текст без разметки."""
        rows = self.connection.execute("""
            SELECT catalog_table, catalog_id, body FROM content_fragments
            WHERE kind = 'description' AND part_key = 'elisey' AND body <> ''
        """).fetchall()
        return {f"{table}:{item_id}": body for table, item_id, body in rows}
