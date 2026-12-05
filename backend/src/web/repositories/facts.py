from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection

from src.ports.enrichment import Fact


class PostgresFactRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save(self, fact: Fact) -> None:
        key = f"{fact.table}:{fact.id}:{fact.source_url}:{fact.feature}:{fact.value}"
        self.connection.execute("""
            INSERT INTO content_evidence (id, catalog_table, catalog_id, feature, fact, quote, url, checked_at, extracted_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET quote = excluded.quote, checked_at = excluded.checked_at,
                                          extracted_by = excluded.extracted_by
            WHERE content_evidence.checked_at IS NULL OR content_evidence.checked_at <= excluded.checked_at
        """, (uuid5(NAMESPACE_URL, key), fact.table, fact.id, fact.feature, str(fact.value),
              fact.evidence, str(fact.source_url), fact.checked_at, fact.extracted_by))
        if fact.feature in {"actor", "director"}:
            self.connection.execute("""
                INSERT INTO content_persons (catalog_table, catalog_id, name, role)
                VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
            """, (fact.table, fact.id, str(fact.value), fact.feature))
