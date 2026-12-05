"""Пересобирает словарь каталога для парсера из PostgreSQL.

    python scripts/build_vocab.py

Пишет `ml/ivi_ml/data/vocab.json`: жанры (каноническое имя → варианты написания),
категории, страны, возрастные рейтинги и диапазон лет. Парсер выбирает фильтры только
из этих значений, поиск раскрывает каноническое имя жанра во все его варианты.
Синонимы жанров — в `ml/ivi_ml/data/genre_synonyms.json`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db import connect  # noqa: E402
from ivi_ml.vocab import VOCAB_PATH, build_vocab, load_genre_synonyms  # noqa: E402
from src.web.repositories.catalog import fetch_catalog, latest_import  # noqa: E402


def write_vocab(conn: psycopg.Connection) -> None:
    imp = latest_import(conn)
    if imp is None:
        raise SystemExit("каталог пуст: сначала scripts/import_catalog.py <дамп>")
    try:
        vocab = build_vocab(fetch_catalog(conn), load_genre_synonyms(), imp.source_sha256)
    except ValueError as e:
        raise SystemExit(str(e)) from e
    VOCAB_PATH.write_text(json.dumps(vocab, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{VOCAB_PATH}: жанров {len(vocab['genres'])}, стран {len(vocab['countries'])}, "
          f"годы {vocab['year_min']}–{vocab['year_max']}")


def main() -> None:
    with connect() as conn:
        write_vocab(conn)


if __name__ == "__main__":
    main()
