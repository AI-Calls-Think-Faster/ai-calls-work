from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection

from src.ports.enrichment import Fact, MOOD_VALENCE_FEATURE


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

    def mood_valence(self) -> dict[str, float]:
        """Последнее значение valence по ключу каталога, с проверкой шкалы Mooduel."""
        rows = self.connection.execute("""
            SELECT DISTINCT ON (catalog_table, catalog_id) catalog_table, catalog_id, fact
            FROM content_evidence
            WHERE feature = %s
            ORDER BY catalog_table, catalog_id, checked_at DESC NULLS LAST, id DESC
        """, (MOOD_VALENCE_FEATURE,)).fetchall()
        scores: dict[str, float] = {}
        for table, item_id, value in rows:
            try:
                score = float(value)
            except (TypeError, ValueError):
                continue
            if -1.0 <= score <= 1.0:
                scores[f"{table}:{item_id}"] = score
        return scores
