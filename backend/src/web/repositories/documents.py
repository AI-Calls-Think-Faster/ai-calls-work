from collections import defaultdict
from collections.abc import Iterable

from ivi_ml.enrichment import Passage
from psycopg import Connection

from src.ports.enrichment import Document, FragmentRecord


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

    def save_fragments(self, rows: Iterable[FragmentRecord]) -> None:
        with self.connection.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO content_fragments
                    (catalog_table, catalog_id, kind, part_key, body, source_url, scope,
                     season_number, episode_number, checked_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (catalog_table, catalog_id, kind, part_key) DO UPDATE
                SET body=excluded.body, source_url=excluded.source_url, scope=excluded.scope,
                    season_number=excluded.season_number, episode_number=excluded.episode_number,
                    checked_at=excluded.checked_at
                WHERE content_fragments.checked_at IS NULL OR excluded.checked_at >= content_fragments.checked_at
            """, ((r.table, r.id, r.kind, r.part_key, r.body, str(r.source_url), r.scope, r.season_number,
                   r.episode_number, r.checked_at) for r in rows))

    def passages(self) -> dict[str, list[Passage]]:
        result = defaultdict(list)
        for table, item_id, kind, part, body, url in self.connection.execute("""
            SELECT catalog_table, catalog_id, kind, part_key, body, source_url FROM content_fragments
            WHERE (kind, part_key) <> ('catalog', 'card')
              AND kind NOT IN ('character_role', 'character_relationship') AND body <> ''
            ORDER BY catalog_table, catalog_id, kind, part_key
        """):
            result[f"{table}:{item_id}"].append(Passage(kind, part, body, url))
        return result
