"""Каталог Иви в PostgreSQL (`catalog_item`, `catalog_import`, схема — src/db/schema.sql).

Единственное место, где перечислены колонки каталога.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import astuple, dataclass, fields
from datetime import datetime

import psycopg
from psycopg.rows import class_row, dict_row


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


def replace_catalog(conn: psycopg.Connection, rows: Iterable[CatalogRow], *, source_name: str,
                    source_sha256: str) -> CatalogImport:
    """Полностью заменяет каталог одной транзакцией: читатели видят старый или новый, не смесь."""
    rows = list(rows)
    counts = {t: sum(r.content_type == t for r in rows) for t in ("movie", "compilation")}
    with conn.transaction(), conn.cursor() as cur:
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


def fetch_catalog(conn: psycopg.Connection) -> list[CatalogRow]:
    # Порядок фиксирован (фильмы, затем сериалы, по id): от него зависят кэш векторов
    # и разрешение ничьих в выдаче.
    with conn.cursor(row_factory=class_row(CatalogRow)) as cur:
        cur.execute(f"SELECT {_COLS} FROM catalog_item ORDER BY content_type = 'compilation', id")
        return cur.fetchall()


def latest_import(conn: psycopg.Connection) -> CatalogImport | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT source_name, source_sha256, movies, compilations, imported_at "
                    "FROM catalog_import ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
    return CatalogImport(**row) if row else None
