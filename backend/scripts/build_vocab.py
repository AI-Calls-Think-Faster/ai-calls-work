"""Собирает словари каталога для парсера запросов из дампа Иви.

    python scripts/build_vocab.py путь/к/ivi_aviahackathon.db

Пишет `src/ml/data/vocab.json`: жанры (каноническое имя → варианты написания в дампе),
категории, страны, возрастные рейтинги и диапазон лет. Парсер выбирает фильтры только
из этих значений, поиск раскрывает каноническое имя жанра во все его варианты.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "ml" / "data" / "vocab.json"

# Один жанр в дампе записан по-разному («Комедии», «Комедия», «Комедийные»).
# Объединяем только явные варианты одного слова; «История» и «Исторические»,
# «Музыка» и «Музыкальные» не сливаем: это может быть разный контент.
GENRE_SYNONYMS = {
    "Комедии": ["Комедия", "Комедийные", "Юмористические"],
    "Драмы": ["Драма"],
    "Боевики": ["Боевик"],
    "Мелодрамы": ["Мелодрама"],
    "Детективы": ["Детектив"],
    "Военные": ["Военный"],
    "Развлекательные": ["Развлекательное"],
    "Для детей": ["Детское"],
}
NOT_A_COUNTRY = {"Unknown", "", None}


def _list(value) -> list:
    if value is None:
        return []
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return [value]
    return parsed if isinstance(parsed, list) else [parsed]


def build(db_path: Path) -> dict:
    con = sqlite3.connect(db_path)
    genres, categories, countries, ages = Counter(), Counter(), Counter(), Counter()
    years: list[int] = []
    for table, year_col in (("movie", "year"), ("compilation", "years")):
        rows = con.execute(f"SELECT genres, categories, origin_country, age_restriction, {year_col} FROM {table}")
        for g, c, country, age, year in rows:
            genres.update(_list(g))
            categories.update(_list(c))
            if country not in NOT_A_COUNTRY:
                countries[country] += 1
            if age is not None:
                ages[int(age)] += 1
            years.extend(int(y) for y in (_list(year) if table == "compilation" else [year]) if y)

    alias_of = {alias: canon for canon, aliases in GENRE_SYNONYMS.items() for alias in aliases}
    genre_map: dict[str, list[str]] = {}
    for raw, _ in genres.most_common():
        genre_map.setdefault(alias_of.get(raw, raw), []).append(raw)
    for canon, variants in genre_map.items():
        if canon not in variants:
            raise SystemExit(f"канонического жанра {canon!r} нет в дампе: поправьте GENRE_SYNONYMS")

    return {
        "source_sha256": hashlib.sha256(db_path.read_bytes()).hexdigest(),
        "genres": genre_map,
        "categories": [c for c, _ in categories.most_common()],
        "countries": [c for c, _ in countries.most_common()],
        "age_ratings": sorted(ages),
        "year_min": min(years),
        "year_max": max(years),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", type=Path)
    args = parser.parse_args()
    vocab = build(args.db)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(vocab, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT}: жанров {len(vocab['genres'])}, стран {len(vocab['countries'])}, "
          f"годы {vocab['year_min']}–{vocab['year_max']}")


if __name__ == "__main__":
    main()
