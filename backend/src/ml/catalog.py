"""Каталог Иви из дампа SQLite и эталонная проверка фильтров `SearchFilters`.

`matches` — справочная реализация фильтров в памяти: на ней работает смысловой
отбор, пока нет SQL-слоя, и по ней же сверяется SQL, когда он появится.
Принятые трактовки:
- жанры и категории — все перечисленные (комедия + драма = оба жанра);
- страны — любая из перечисленных;
- год сериала — год первого сезона («вышел», а не «шёл»);
- `age_max` — позиция без возрастного рейтинга не проходит: детский фильтр не
  должен пропускать неизвестное;
- `rating_min` — позиция без рейтинга не проходит.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.web.schemas.search import SearchFilters

NOT_A_COUNTRY = {"Unknown", ""}


def _norm(value: str) -> str:
    return " ".join(value.lower().replace("ё", "е").split())


@dataclass(frozen=True)
class CatalogItem:
    table: str  # movie | compilation
    id: int
    title: str
    synopsis: str
    years: tuple[int, ...]
    genres: tuple[str, ...]  # канонические, по словарю vocab.json
    categories: tuple[str, ...]
    age: int | None
    country: str | None
    rating: float | None
    poster: str | None

    @property
    def key(self) -> str:
        return f"{self.table}:{self.id}"

    @property
    def year(self) -> int | None:
        return self.years[0] if self.years else None

    @property
    def ivi_url(self) -> str:
        # movie.id совпадает с id на ivi.ru; у сериалов /watch/<id> отдаёт 404 (проверено 04.12).
        return f"https://www.ivi.ru/watch/{self.id}"

    def doc_text(self) -> str:
        """Текст для поиска: название, жанры, синопсис."""
        return f"{self.title}. {', '.join(self.genres)}. {self.synopsis}".strip()


def _list(raw: Any) -> list:
    if raw in (None, ""):
        return []
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    value = json.loads(raw) if isinstance(raw, str) else raw
    return value if isinstance(value, list) else [value]


def load_catalog(db_path: Path, vocab: dict[str, Any]) -> list[CatalogItem]:
    genre_index = {_norm(v): canon for canon, variants in vocab["genres"].items() for v in [canon, *variants]}
    items: list[CatalogItem] = []
    con = sqlite3.connect(db_path)
    try:
        for table, year_col in (("movie", "year"), ("compilation", "years")):
            rows = con.execute(
                f"SELECT id, title, synopsis, {year_col}, genres, categories, age_restriction, "
                f"origin_country, ivi_rating, poster FROM {table}"
            )
            for id_, title, synopsis, years, genres, categories, age, country, rating, poster in rows:
                year_list = _list(years) if table == "compilation" else [years]
                canon: list[str] = []
                for g in _list(genres):
                    c = genre_index.get(_norm(str(g)), str(g))
                    if c not in canon:
                        canon.append(c)
                items.append(CatalogItem(
                    table=table,
                    id=int(id_),
                    title=title or "",
                    synopsis=synopsis or "",
                    years=tuple(sorted(int(y) for y in year_list if y)),
                    genres=tuple(canon),
                    categories=tuple(str(c) for c in _list(categories)),
                    age=int(age) if age is not None else None,
                    country=None if (country or "") in NOT_A_COUNTRY else country,
                    rating=float(rating) if rating is not None else None,
                    poster=poster,
                ))
    finally:
        con.close()
    return items


def catalog_fingerprint(items: list[CatalogItem]) -> str:
    """Хэш текстов каталога: индекс эмбеддингов пересобирается, только если он сменился."""
    h = hashlib.sha256()
    for it in items:
        h.update(f"{it.key}\t{it.doc_text()}\n".encode("utf-8"))
    return h.hexdigest()[:16]


def matches(item: CatalogItem, f: SearchFilters) -> bool:
    if f.content_type and item.table != f.content_type:
        return False
    if f.title and _norm(f.title) not in _norm(item.title):
        return False
    if f.genres and not set(f.genres) <= set(item.genres):
        return False
    if f.categories and not set(f.categories) <= set(item.categories):
        return False
    if f.origin_country and item.country not in f.origin_country:
        return False
    if f.year_from is not None or f.year_to is not None:
        year = item.year
        if year is None:
            return False
        if f.year_from is not None and year < f.year_from:
            return False
        if f.year_to is not None and year > f.year_to:
            return False
    if f.age_max is not None and (item.age is None or item.age > f.age_max):
        return False
    if f.rating_min is not None and (item.rating is None or item.rating < f.rating_min):
        return False
    return True


def has_filters(f: SearchFilters) -> bool:
    return any(v not in (None, [], "") for v in f.model_dump().values())
