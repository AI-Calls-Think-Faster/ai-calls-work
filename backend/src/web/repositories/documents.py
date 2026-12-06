from collections.abc import Iterator
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.ports.enrichment import Document, FragmentRecord


class PostgresDocumentRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save(self, doc: Document) -> None:
        self._upsert(doc.table, doc.id, "description", "elisey", doc.description, str(doc.source_url))
        if doc.kp_id is not None:
            self.connection.execute("""
                INSERT INTO content_external_ids (catalog_table, catalog_id, source, external_id, url)
                VALUES (%s, %s, 'kinopoisk', %s, %s) ON CONFLICT DO NOTHING
            """, (doc.table, doc.id, str(doc.kp_id), f"https://www.kinopoisk.ru/film/{doc.kp_id}/"))

    def save_fragment(self, fragment: FragmentRecord) -> None:
        self._upsert(fragment.table, fragment.id, fragment.kind, fragment.part_key,
                     fragment.body, str(fragment.source_url))

    def _upsert(self, table: str, item_id: int, kind: str, part_key: str, body: str, url: str) -> None:
        self.connection.execute("""
            INSERT INTO content_fragments (catalog_table, catalog_id, kind, part_key, body, source_url)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (catalog_table, catalog_id, kind, part_key) DO UPDATE
            SET body = excluded.body, source_url = excluded.source_url
        """, (table, item_id, kind, part_key, body, url))

    def fragments(self) -> Iterator[dict[str, Any]]:
        with self.connection.transaction(), self.connection.cursor(name="search_fragments", row_factory=dict_row) as cursor:
            cursor.itersize = 512
            cursor.execute("""
                SELECT catalog_table AS "table", catalog_id AS id, kind, part_key, body, source_url
                FROM content_fragments
                WHERE NOT (kind = 'description' AND part_key IN ('elisey', 'ivi'))
                  AND kind NOT IN ('chunk', 'catalog')
                ORDER BY catalog_table, catalog_id, kind, part_key
            """)
            yield from cursor

    def descriptions(self) -> dict[str, str]:
        """Описания Иви из обогащения: «таблица:id» → текст без разметки."""
        rows = self.connection.execute("""
            SELECT DISTINCT ON (catalog_table, catalog_id) catalog_table, catalog_id, body FROM content_fragments
            WHERE kind = 'description' AND part_key IN ('elisey', 'ivi') AND body <> ''
            ORDER BY catalog_table, catalog_id, (part_key = 'elisey') DESC
        """).fetchall()
        return {f"{table}:{item_id}": body for table, item_id, body in rows}
