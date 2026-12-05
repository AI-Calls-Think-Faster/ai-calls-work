from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from psycopg import errors

from src.core.config import PostgresSettings
from src.db import connect

AUTH_TABLES = (
    "users", "refresh_sessions", "password_reset_challenges", "password_reset_grants",
)


def test_migration_roundtrip(alembic_config: Config, migrated_postgres: PostgresSettings):
    with connect(migrated_postgres, autocommit=True) as connection:
        connection.execute("CREATE TABLE auth_migration_catalog_sentinel (id integer)")
        try:
            command.downgrade(alembic_config, "base")
            for table in AUTH_TABLES:
                assert connection.execute("SELECT to_regclass(%s)", (table,)).fetchone() == (None,)
            assert connection.execute("SELECT to_regclass('auth_migration_catalog_sentinel')").fetchone()[0]
        finally:
            command.upgrade(alembic_config, "head")
            connection.execute("DROP TABLE auth_migration_catalog_sentinel")
        for table in AUTH_TABLES:
            assert connection.execute("SELECT to_regclass(%s)", (table,)).fetchone() == (table,)


def test_dbml_constraints(database):
    with pytest.raises(errors.CheckViolation):
        database.execute("INSERT INTO users (email, password_hash) VALUES (' ', 'test')")
    user_id = database.execute(
        "INSERT INTO users (email, password_hash) VALUES ('schema@example.com', 'test') RETURNING id",
    ).fetchone()[0]
    family_id = uuid4()
    insert = """
        INSERT INTO refresh_sessions (user_id, family_id, generation, token_hash, expires_at)
        VALUES (%s, %s, %s, %s, now() + interval '1 hour')
    """
    database.execute(insert, (user_id, family_id, 0, bytes(32)))
    with pytest.raises(errors.UniqueViolation, match="refresh_active_family_idx"):
        database.execute(insert, (user_id, family_id, 1, b"x" * 32))
    with pytest.raises(errors.CheckViolation, match="refresh_session_hash_size"):
        database.execute(insert, (user_id, uuid4(), 0, b"short"))

    challenge = """
        INSERT INTO password_reset_challenges (user_id, code_mac, expires_at)
        VALUES (%s, %s, now() + interval '1 hour') RETURNING id
    """
    challenge_id = database.execute(challenge, (user_id, bytes(32))).fetchone()[0]
    with pytest.raises(errors.UniqueViolation, match="reset_active_challenge_idx"):
        database.execute(challenge, (user_id, bytes(32)))
    with pytest.raises(errors.CheckViolation, match="reset_challenge_attempts"):
        database.execute("UPDATE password_reset_challenges SET attempts_used = 6")
    database.execute(
        """
        INSERT INTO password_reset_grants (challenge_id, token_hash, expires_at)
        VALUES (%s, %s, now() + interval '1 hour')
        """,
        (challenge_id, bytes(32)),
    )
    database.execute("DELETE FROM users WHERE id = %s", (user_id,))
    assert database.execute("SELECT count(*) FROM refresh_sessions").fetchone() == (0,)
    assert database.execute("SELECT count(*) FROM password_reset_grants").fetchone() == (0,)
