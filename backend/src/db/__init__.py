"""PostgreSQL: подключение по настройкам `POSTGRES__*` и схема хранилища."""
from __future__ import annotations

from pathlib import Path

import psycopg

from src.core.config import PostgresSettings, get_settings

SCHEMA_SQL = Path(__file__).with_name("schema.sql")


def connect(settings: PostgresSettings | None = None, **kwargs) -> psycopg.Connection:
    s = settings or get_settings().postgres
    return psycopg.connect(s.conninfo, password=s.password.get_secret_value() or None, **kwargs)


def apply_schema(conn: psycopg.Connection) -> None:
    """Создаёт недостающие таблицы. Повторный запуск ничего не ломает."""
    conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
