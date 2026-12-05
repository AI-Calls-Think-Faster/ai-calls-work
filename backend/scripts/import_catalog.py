"""Загружает дамп организаторов в PostgreSQL и пересобирает словарь парсера.

    python scripts/import_catalog.py путь/к/ivi_aviahackathon.db

Подключение — из `POSTGRES__*` в backend/.env. Каталог заменяется целиком одной
транзакцией, в `catalog_import` остаётся SHA-256 дампа. Затем из базы
пересобирается `ml/ivi_ml/data/vocab.json` (то же делает `scripts/build_vocab.py`).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_vocab import write_vocab  # noqa: E402
from src.db import apply_schema, connect  # noqa: E402
from src.db.ivi_dump import read_dump  # noqa: E402
from src.web.repositories.catalog import replace_catalog  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dump", type=Path)
    args = parser.parse_args()
    sha = hashlib.sha256(args.dump.read_bytes()).hexdigest()
    with connect() as conn:
        apply_schema(conn)
        imp = replace_catalog(conn, read_dump(args.dump), source_name=args.dump.name, source_sha256=sha)
        print(f"каталог: фильмов {imp.movies}, сериалов {imp.compilations}, дамп {imp.source_sha256[:12]}…")
        write_vocab(conn)


if __name__ == "__main__":
    main()
