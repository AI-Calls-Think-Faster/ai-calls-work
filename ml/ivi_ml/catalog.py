"""Каталог Иви для поиска (строки из PostgreSQL) и эталонная проверка фильтров `SearchFilters`.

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
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from ivi_ml.contracts import SearchFilters
from ivi_ml.enrichment import Feature, Fragment


class CatalogRow(Protocol):
    """Строка каталога, которую отдаёт хранилище бэкенда (`src/web/repositories/catalog.py`).

    ML не знает о базе: подходит любой объект с этими полями.
    """

    content_type: str  # movie | compilation
    id: int
    title: str
    synopsis: str
    years: list[int]
    genres: list[str]
    categories: list[str]
    age_restriction: int | None
    origin_country: list[str] | str | None
    ivi_rating: float | None
    poster: str | None


def country_names(value: list[str] | str | None) -> list[str]:
    return value if isinstance(value, list) else [value] if value else []


def normalize_catalog_text(value: str) -> str:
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
    countries: tuple[str, ...] = ()
    # Полное описание из API Иви (обогащение); в дампе синопсис урезан до ~200 символов.
    description: str = ""
    # Внешние тексты и факты (ivi_ml/enrichment.py): сюжеты, персонажи, место и время действия.
    fragments: tuple[Fragment, ...] = ()
    features: tuple[Feature, ...] = ()

    @property
    def origin_countries(self) -> tuple[str, ...]:
        return self.countries or ((self.country,) if self.country else ())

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

    @property
    def evidence_text(self) -> str:
        """Описание, по которому проверяются условия: полное из API Иви, если загружено."""
        return self.description or self.synopsis

    def doc_text(self) -> str:
        """Текст для векторов: название, жанры, синопсис дампа (от него зависит кэш индекса)."""
        return f"{self.title}. {', '.join(self.genres)}. {self.synopsis}".strip()

    def search_text(self) -> str:
        """Текст для BM25: то же плюс полное описание Иви. Внешние тексты — отдельным полем
        (`enrichment.search_extra`), иначе длинная статья размывает совпадения в описании."""
        return f"{self.doc_text()} {self.description}".strip()


def load_catalog(rows: Iterable[CatalogRow], vocab: dict[str, Any]) -> list[CatalogItem]:
    """Строки каталога → позиции поиска с каноническими жанрами по словарю."""
    genre_index = {
        normalize_catalog_text(v): canon for canon, variants in vocab["genres"].items() for v in [canon, *variants]
    }
    items: list[CatalogItem] = []
    for r in rows:
        canon: list[str] = []
        for g in r.genres:
            c = genre_index.get(normalize_catalog_text(g), g)
            if c not in canon:
                canon.append(c)
        items.append(CatalogItem(
            table=r.content_type,
            id=r.id,
            title=r.title,
            synopsis=r.synopsis,
            years=tuple(r.years),
            genres=tuple(canon),
            categories=tuple(r.categories),
            age=r.age_restriction,
            countries=tuple(country_names(r.origin_country)),
            country=", ".join(country_names(r.origin_country)) or None,
            rating=r.ivi_rating,
            poster=r.poster,
        ))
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
    if f.title and normalize_catalog_text(f.title) not in normalize_catalog_text(item.title):
        return False
    if f.genres and not set(f.genres) <= set(item.genres):
        return False
    if f.excluded_genres and (not item.genres or not set(f.excluded_genres).isdisjoint(item.genres)):
        return False
    if f.categories and not set(f.categories) <= set(item.categories):
        return False
    if f.origin_country and set(f.origin_country).isdisjoint(item.origin_countries):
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
