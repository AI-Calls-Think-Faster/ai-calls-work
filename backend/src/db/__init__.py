"""PostgreSQL: подключение по настройкам `POSTGRES__*` и схема хранилища."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg

from src.core.config import PostgresSettings, get_settings
from src.web.repositories.contracts import StorageUnavailable

SCHEMA_SQL = Path(__file__).with_name("schema.sql")


def connect(settings: PostgresSettings | None = None, **kwargs) -> psycopg.Connection:
    s = settings or get_settings().postgres
    return psycopg.connect(s.conninfo, password=s.password.get_secret_value() or None, **kwargs)


@contextmanager
def repository_connection(settings: PostgresSettings) -> Iterator[psycopg.Connection]:
    try:
        with connect(settings) as conn:
            yield conn
    except (psycopg.OperationalError, psycopg.errors.UndefinedTable) as error:
        raise StorageUnavailable from error


def apply_schema(conn: psycopg.Connection) -> None:
    """Создаёт недостающие таблицы. Повторный запуск ничего не ломает."""
    conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
