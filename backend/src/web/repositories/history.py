from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Protocol
from uuid import UUID

import psycopg
from psycopg.rows import class_row, dict_row

from src.core.config import PostgresSettings
from src.db import connect
from src.web.repositories.catalog import COLUMNS, CatalogRow
from src.web.repositories.contracts import StorageUnavailable

TitlePosition = tuple[str, str, int]
HistoryPosition = tuple[datetime, str, int]


class HistoryRepository(Protocol):
    def titles(self, query: str, limit: int, after: TitlePosition | None) -> list[CatalogRow]: ...
    def history(self, profile: UUID, limit: int, after: HistoryPosition | None) -> list[tuple[CatalogRow, datetime]]: ...
    def keys(self, profile: UUID) -> set[tuple[str, int]]: ...
    def mark(self, profile: UUID, table: str, item_id: int) -> bool: ...
    def remove(self, profile: UUID, table: str, item_id: int) -> None: ...


class PostgresHistoryRepository:
    def __init__(self, settings: PostgresSettings) -> None:
        self.settings = settings

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        try:
            with connect(self.settings) as conn:
                yield conn
        except (psycopg.OperationalError, psycopg.errors.UndefinedTable) as error:
            raise StorageUnavailable from error

    def titles(self, query: str, limit: int, after: TitlePosition | None) -> list[CatalogRow]:
        sql = f"""
            SELECT {', '.join(COLUMNS)} FROM catalog_item
            WHERE strpos(lower(title COLLATE pg_catalog."unicode"), lower(%s::text COLLATE pg_catalog."unicode")) > 0
        """
        params = [query]
        if after is not None:
            sql += " AND (title, content_type, id) > (%s, %s, %s)"
            params.extend(after)
        with self.connection() as conn, conn.cursor(row_factory=class_row(CatalogRow)) as cur:
            cur.execute(sql + " ORDER BY title, content_type, id LIMIT %s", [*params, limit])
            return cur.fetchall()

    def history(self, profile: UUID, limit: int, after: HistoryPosition | None) -> list[tuple[CatalogRow, datetime]]:
        columns = ", ".join(f"c.{name}" for name in COLUMNS)
        sql = f"""
            SELECT {columns}, h.added_at FROM watch_history h JOIN catalog_item c
              ON (c.content_type, c.id) = (h.catalog_table, h.catalog_id)
            WHERE h.profile_id = %s
        """
        params = [profile]
        if after is not None:
            sql += " AND (h.added_at, h.catalog_table, h.catalog_id) < (%s, %s, %s)"
            params.extend(after)
        with self.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql + " ORDER BY h.added_at DESC, h.catalog_table DESC, h.catalog_id DESC LIMIT %s",
                        [*params, limit])
            result = []
            for row in cur:
                added_at = row.pop("added_at")
                result.append((CatalogRow(**row), added_at))
            return result

    def keys(self, profile: UUID) -> set[tuple[str, int]]:
        with self.connection() as conn:
            return set(conn.execute("SELECT catalog_table, catalog_id FROM watch_history WHERE profile_id = %s",
                                    (profile,)).fetchall())

    def mark(self, profile: UUID, table: str, item_id: int) -> bool:
        with self.connection() as conn:
            row = conn.execute("""
                WITH item AS (
                    SELECT content_type, id FROM catalog_item WHERE content_type = %s AND id = %s FOR KEY SHARE
                ), saved AS (
                    INSERT INTO watch_history (profile_id, catalog_table, catalog_id)
                    SELECT %s, content_type, id FROM item ON CONFLICT DO NOTHING
                )
                SELECT EXISTS (SELECT FROM item)
            """, (table, item_id, profile)).fetchone()
            return row[0]

    def remove(self, profile: UUID, table: str, item_id: int) -> None:
        with self.connection() as conn:
            conn.execute("DELETE FROM watch_history WHERE profile_id = %s AND catalog_table = %s AND catalog_id = %s",
                         (profile, table, item_id))
