"""Словари каталога для парсера: жанры, категории, страны, возрастные рейтинги, годы.

`data/vocab.json` собирается из каталога в PostgreSQL (`scripts/build_vocab.py`) и лежит
в репозитории: парсеру и тестам не нужна база. Жанры сводятся к каноническим именам
по `data/genre_synonyms.json`.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.web.repositories.catalog import CatalogRow

DATA_DIR = Path(__file__).resolve().parent / "data"
VOCAB_PATH = DATA_DIR / "vocab.json"
GENRE_SYNONYMS_PATH = DATA_DIR / "genre_synonyms.json"


@lru_cache
def load_vocab() -> dict[str, Any]:
    return json.loads(VOCAB_PATH.read_text(encoding="utf-8"))


def load_genre_synonyms() -> dict[str, list[str]]:
    raw = json.loads(GENRE_SYNONYMS_PATH.read_text(encoding="utf-8"))
    return {canon: aliases for canon, aliases in raw.items() if not canon.startswith("_")}


def _by_count(counter: Counter) -> list:
    # ничьи — по имени: словарь не зависит от порядка строк в базе
    return [v for v, _ in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))]


def build_vocab(rows: Iterable[CatalogRow], synonyms: dict[str, list[str]], source_sha256: str) -> dict[str, Any]:
    genres, categories, countries, ages = Counter(), Counter(), Counter(), Counter()
    years: list[int] = []
    for r in rows:
        genres.update(r.genres)
        categories.update(r.categories)
        if r.origin_country:
            countries[r.origin_country] += 1
        if r.age_restriction is not None:
            ages[r.age_restriction] += 1
        years.extend(r.years)

    alias_of = {alias: canon for canon, aliases in synonyms.items() for alias in aliases}
    genre_map: dict[str, list[str]] = {}
    for raw in _by_count(genres):
        genre_map.setdefault(alias_of.get(raw, raw), []).append(raw)
    for canon, variants in genre_map.items():
        if canon not in variants:
            raise ValueError(f"канонического жанра {canon!r} нет в каталоге: поправьте {GENRE_SYNONYMS_PATH.name}")

    return {
        "source_sha256": source_sha256,
        "genres": genre_map,
        "categories": _by_count(categories),
        "countries": _by_count(countries),
        "age_ratings": sorted(ages),
        "year_min": min(years),
        "year_max": max(years),
    }
