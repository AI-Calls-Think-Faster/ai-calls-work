"""Чтение дампа организаторов `ivi_aviahackathon.db` (SQLite).

Единственное место, которое знает схему дампа: таблицы `movie` и `compilation`,
списки в JSON-строках, год фильма — `year`, годы сериала — JSON-список `years`.
Здесь же чистка значений, чтобы дальше по коду её не повторять.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from src.web.repositories.catalog import CatalogRow

# таблица дампа → колонка с годами
DUMP_TABLES = {"movie": "year", "compilation": "years"}
NOT_A_COUNTRY = {"Unknown", ""}


def _list(raw: Any) -> list:
    if raw in (None, ""):
        return []
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return [raw]
    return raw if isinstance(raw, list) else [raw]


def read_dump(path: Path) -> Iterator[CatalogRow]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        for table, year_col in DUMP_TABLES.items():
            rows = con.execute(
                f"SELECT id, title, synopsis, {year_col}, genres, categories, age_restriction, "
                f"origin_country, ivi_rating, poster FROM {table}"
            )
            for id_, title, synopsis, years, genres, categories, age, country, rating, poster in rows:
                yield CatalogRow(
                    content_type=table,
                    id=int(id_),
                    title=title or "",
                    synopsis=synopsis or "",
                    years=sorted(int(y) for y in _list(years) if y),
                    genres=[str(g) for g in _list(genres)],
                    categories=[str(c) for c in _list(categories)],
                    age_restriction=int(age) if age is not None else None,
                    origin_country=[str(c).strip() for c in _list(country) if str(c).strip() not in NOT_A_COUNTRY],
                    ivi_rating=float(rating) if rating is not None else None,
                    poster=poster or None,
                )
    finally:
        con.close()
