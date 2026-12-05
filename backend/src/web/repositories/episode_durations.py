from collections.abc import Iterable

from psycopg import Connection

from src.ports.enrichment import EpisodeDurationRecord


class PostgresEpisodeDurationRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def save_all(self, rows: Iterable[EpisodeDurationRecord]) -> None:
        with self.connection.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO episode_duration
                    (catalog_table, catalog_id, season_number, episode_number, duration_minutes,
                     tvmaze_episode_id, evidence, source_url, checked_at, extracted_by)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (catalog_table, catalog_id, season_number, episode_number) DO UPDATE SET
                    duration_minutes=excluded.duration_minutes, tvmaze_episode_id=excluded.tvmaze_episode_id,
                    evidence=excluded.evidence, source_url=excluded.source_url, checked_at=excluded.checked_at,
                    extracted_by=excluded.extracted_by
                WHERE excluded.checked_at >= episode_duration.checked_at
            """, ((r.table, r.id, r.season_number, r.episode_number, r.value, r.tvmaze_episode_id,
                   r.evidence, str(r.source_url), r.checked_at, r.extracted_by) for r in rows))
