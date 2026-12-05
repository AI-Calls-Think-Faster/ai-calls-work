"""Загружает дамп организаторов в PostgreSQL и пересобирает словарь парсера.

    python scripts/import_catalog.py путь/к/ivi_aviahackathon.db

Подключение — из `POSTGRES__*` в backend/.env. Каталог заменяется целиком одной
транзакцией, в `catalog_import` остаётся SHA-256 дампа. Затем из базы
пересобирается словарь в `VOCAB_PATH` (то же делает `scripts/build_vocab.py`).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.seed_search import seed  # noqa: E402
from src.core.config import get_settings  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dump", type=Path)
    seed(get_settings(), parser.parse_args().dump)


if __name__ == "__main__":
    main()
