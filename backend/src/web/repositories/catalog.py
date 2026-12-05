"""Каталог Иви в PostgreSQL (`catalog_item`, `catalog_import`, схема — src/db/schema.sql).

Единственное место, где перечислены колонки каталога.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import astuple, dataclass, fields
from datetime import datetime
from typing import Protocol

import psycopg
from psycopg.rows import class_row


@dataclass(frozen=True)
class CatalogRow:
    content_type: str  # movie | compilation
    id: int
    title: str
    synopsis: str
    years: list[int]
    genres: list[str]
    categories: list[str]
    age_restriction: int | None
    origin_country: list[str]
    ivi_rating: float | None
    poster: str | None


@dataclass(frozen=True)
class CatalogImport:
    source_name: str
    source_sha256: str
    movies: int
    compilations: int
    imported_at: datetime


COLUMNS = tuple(f.name for f in fields(CatalogRow))
_COLS = ", ".join(COLUMNS)
TitlePosition = tuple[str, str, int]


class CatalogRepository(Protocol):
    def fetch_all(self) -> list[CatalogRow]: ...
    def latest_import(self) -> CatalogImport | None: ...
    def replace(self, rows: Iterable[CatalogRow], *, source_name: str, source_sha256: str) -> CatalogImport: ...
    def titles(self, query: str, limit: int, after: TitlePosition | None) -> list[CatalogRow]: ...


class PostgresCatalogRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        self.connection = connection

    def lock_import(self) -> None:
        self.connection.execute("SELECT pg_advisory_xact_lock(37021206)")

    def replace(self, rows: Iterable[CatalogRow], *, source_name: str, source_sha256: str) -> CatalogImport:
        """Полностью заменяет каталог одной транзакцией: читатели видят старый или новый, не смесь."""
        rows = list(rows)
        counts = {t: sum(r.content_type == t for r in rows) for t in ("movie", "compilation")}
        with self.connection.transaction(), self.connection.cursor() as cur:
            cur.execute("LOCK TABLE catalog_item IN SHARE ROW EXCLUSIVE MODE")
            cur.execute("CREATE TEMP TABLE incoming_catalog (LIKE catalog_item INCLUDING INDEXES) ON COMMIT DROP")
            cur.executemany(
                f"INSERT INTO incoming_catalog ({_COLS}) VALUES ({', '.join(['%s'] * len(COLUMNS))})",
                [astuple(r) for r in rows],
            )
            updates = ", ".join(f"{col} = EXCLUDED.{col}" for col in COLUMNS[2:])
            cur.execute(
                f"INSERT INTO catalog_item ({_COLS}) SELECT {_COLS} FROM incoming_catalog "
                f"ON CONFLICT (content_type, id) DO UPDATE SET {updates}"
            )
            cur.execute("""
                DELETE FROM catalog_item c WHERE NOT EXISTS (
                    SELECT 1 FROM incoming_catalog i WHERE (i.content_type, i.id) = (c.content_type, c.id)
                )
            """)
            cur.execute("DROP TABLE incoming_catalog")
            cur.execute(
                "INSERT INTO catalog_import (source_name, source_sha256, movies, compilations) "
                "VALUES (%s, %s, %s, %s) RETURNING source_name, source_sha256, movies, compilations, imported_at",
                (source_name, source_sha256, counts["movie"], counts["compilation"]),
            )
            return CatalogImport(*cur.fetchone())

    def fetch_all(self) -> list[CatalogRow]:
        # Порядок фиксирован (фильмы, затем сериалы, по id): от него зависят кэш векторов
        # и разрешение ничьих в выдаче.
        with self.connection.cursor(row_factory=class_row(CatalogRow)) as cur:
            cur.execute(f"SELECT {_COLS} FROM catalog_item ORDER BY content_type = 'compilation', id")
            return cur.fetchall()

    def latest_import(self) -> CatalogImport | None:
        with self.connection.cursor(row_factory=class_row(CatalogImport)) as cur:
            cur.execute("SELECT source_name, source_sha256, movies, compilations, imported_at "
                        "FROM catalog_import ORDER BY id DESC LIMIT 1")
            return cur.fetchone()

    def titles(self, query: str, limit: int, after: TitlePosition | None) -> list[CatalogRow]:
        sql = f"""
            SELECT {', '.join(COLUMNS)} FROM catalog_item
            WHERE strpos(lower(title COLLATE pg_catalog."unicode"), lower(%s::text COLLATE pg_catalog."unicode")) > 0
        """
        params = [query]
        if after is not None:
            sql += " AND (title, content_type, id) > (%s, %s, %s)"
            params.extend(after)
        with self.connection.cursor(row_factory=class_row(CatalogRow)) as cur:
            cur.execute(sql + " ORDER BY title, content_type, id LIMIT %s", [*params, limit])
            return cur.fetchall()
