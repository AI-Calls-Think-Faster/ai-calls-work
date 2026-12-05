"""Migrate, import the supplied SQLite dump, generate parser vocabulary and warm the index."""
import argparse
import hashlib
from pathlib import Path

from alembic import command
from alembic.config import Config

from scripts.build_vocab import write_vocab
from src.core.config import BACKEND_DIR, Settings, get_settings
from src.db import connect
from src.db.ivi_dump import read_dump
from src.services.demo_profiles import seed_demo_profiles
from src.services.ml import build_search_service
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.demo_profiles import PostgresDemoProfileRepository


def seed(settings: Settings, dump: Path) -> None:
    with dump.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["postgres"] = settings.postgres
    command.upgrade(config, "head")
    with connect(settings.postgres) as conn:
        catalog = PostgresCatalogRepository(conn)
        catalog.lock_import()
        previous = catalog.latest_import()
        if previous is None or previous.source_sha256 != digest:
            catalog.replace(read_dump(dump), source_name=dump.name, source_sha256=digest)
        if settings.demo_profiles_enabled:
            seed_demo_profiles(PostgresDemoProfileRepository(conn))
        write_vocab(catalog, settings.vocab_path)
    if settings.search_dense:
        build_search_service(settings, dense=True)
    print(f"Каталог готов. SHA-256 {digest}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    seed(get_settings(), parser.parse_args().dump)


if __name__ == "__main__":
    main()
