from collections.abc import Iterator
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection
from psycopg.rows import dict_row

from src.ports.enrichment import Fact


class PostgresFactRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save(self, fact: Fact) -> None:
        identifier = fact.external_identifier()
        if identifier is not None:
            self._save_external_id(fact, *identifier)
            return
        key = f"{fact.table}:{fact.id}:{fact.source_url}:{fact.feature}:{fact.value}"
        self.connection.execute("""
            INSERT INTO content_evidence (id, catalog_table, catalog_id, feature, fact, quote, url, checked_at, extracted_by, qualifier)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET quote = excluded.quote, checked_at = excluded.checked_at,
                                          extracted_by = excluded.extracted_by,
                                          qualifier = COALESCE(excluded.qualifier, content_evidence.qualifier)
            WHERE content_evidence.checked_at IS NULL OR content_evidence.checked_at <= excluded.checked_at
        """, (uuid5(NAMESPACE_URL, key), fact.table, fact.id, fact.feature, str(fact.value),
              fact.evidence, str(fact.source_url), fact.checked_at, fact.extracted_by,
              fact.actor if fact.feature == "character" else None))
        if fact.feature in {"actor", "director"}:
            self.connection.execute("""
                INSERT INTO content_persons (catalog_table, catalog_id, name, role)
                VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
            """, (fact.table, fact.id, str(fact.value), fact.feature))

    def _save_external_id(self, fact: Fact, provider: str, value: str) -> None:
        self.connection.execute("""
            INSERT INTO content_external_ids (catalog_table, catalog_id, source, external_id, url)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (catalog_table, catalog_id, source, external_id)
            DO UPDATE SET url = excluded.url
        """, (fact.table, fact.id, provider, value, str(fact.source_url)))

    def features(self) -> Iterator[dict[str, Any]]:
        with self.connection.transaction(), self.connection.cursor(name="search_features", row_factory=dict_row) as cursor:
            cursor.itersize = 512
            cursor.execute("""
                SELECT catalog_table AS "table", catalog_id AS id, feature, fact AS value,
                       quote AS evidence, url AS source_url, qualifier AS actor
                FROM content_evidence
                ORDER BY catalog_table, catalog_id, feature, fact,
                         checked_at DESC NULLS LAST, qualifier NULLS LAST, id
            """)
            yield from cursor
