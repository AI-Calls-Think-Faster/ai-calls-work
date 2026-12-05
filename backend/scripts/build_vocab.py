"""Пересобирает словарь каталога для парсера из PostgreSQL.

    python scripts/build_vocab.py

Пишет `VOCAB_PATH` (по умолчанию `backend/var/vocab.json`): жанры (каноническое имя → варианты написания),
категории, страны, возрастные рейтинги и диапазон лет. Парсер выбирает фильтры только
из этих значений, поиск раскрывает каноническое имя жанра во все его варианты.
Синонимы жанров — в `ml/ivi_ml/data/genre_synonyms.json`.
"""
from __future__ import annotations

import json
import sys
from tempfile import NamedTemporaryFile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.config import get_settings
from src.db import connect  # noqa: E402
from ivi_ml.vocab import VOCAB_PATH, build_vocab, load_genre_synonyms  # noqa: E402
from src.ports.catalog import CatalogRepository
from src.web.repositories.catalog import PostgresCatalogRepository  # noqa: E402


def write_vocab(catalog: CatalogRepository, path: Path = VOCAB_PATH) -> None:
    imp = catalog.latest_import()
    if imp is None:
        raise SystemExit("каталог пуст: сначала scripts/import_catalog.py <дамп>")
    try:
        vocab = build_vocab(catalog.fetch_all(), load_genre_synonyms(), imp.source_sha256)
    except ValueError as e:
        raise SystemExit(str(e)) from e
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as output:
        json.dump(vocab, output, ensure_ascii=False, indent=1)
        output.write("\n")
    Path(output.name).replace(path)
    print(f"{path}: жанров {len(vocab['genres'])}, стран {len(vocab['countries'])}, "
          f"годы {vocab['year_min']}–{vocab['year_max']}")


def main() -> None:
    with connect() as conn:
        write_vocab(PostgresCatalogRepository(conn), get_settings().vocab_path)


if __name__ == "__main__":
    main()
