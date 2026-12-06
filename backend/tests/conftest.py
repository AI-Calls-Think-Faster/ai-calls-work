import os
import secrets
import shlex
import shutil
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import Connection
from pydantic import SecretStr

from src.core.config import AuthSettings, PostgresSettings, Settings, SMTPSettings
from src.db import connect
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.web.routers.auth import auth_router
from src.web.routers.demo import demo_router
from src.web.routers.history import history_router
from src.web.routers.health import health_router
from src.web.routers.search import search_router
from src.web.routers.users import users_router

BACKEND = Path(__file__).resolve().parents[1]
ORIGIN = "http://localhost:5173"
JWT_SECRET = secrets.token_urlsafe(48)
RESET_SECRET = secrets.token_urlsafe(48)


class FakeMailer:
    configured = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, int]] = []

    async def send_code(self, recipient: str, code: str, ttl_s: int) -> None:
        self.sent.append((recipient, code, ttl_s))


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _postgres_tool(name: str) -> str:
    executable = shutil.which(name)
    if executable:
        return executable
    pg_config = shutil.which("pg_config")
    if pg_config:
        bindir = subprocess.check_output([pg_config, "--bindir"], text=True).strip()
        candidate = Path(bindir) / name
        if candidate.is_file():
            return str(candidate)
    pytest.skip(f"Install PostgreSQL server tools to run the integration suite ({name})")


@pytest.fixture(scope="session")
def postgres(tmp_path_factory: pytest.TempPathFactory) -> Iterator[PostgresSettings]:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("Run the temporary PostgreSQL cluster as a non-root user")
    initdb, pg_ctl = _postgres_tool("initdb"), _postgres_tool("pg_ctl")
    directory = tmp_path_factory.mktemp("auth-postgres")
    data = directory / "data"
    password_file = directory / "password"
    password = secrets.token_urlsafe(32)
    password_file.write_text(password + "\n", encoding="utf-8")
    username = "ivi_auth_test"
    port = _free_port()
    subprocess.run(
        [
            initdb, "-D", str(data), "--username", username, "--pwfile", str(password_file),
            "--auth-local=trust", "--auth-host=scram-sha-256",
            "--encoding=UTF8", "--no-locale",
        ],
        check=True, capture_output=True, text=True,
    )
    password_file.unlink()
    server_options = shlex.join(["-h", "127.0.0.1", "-p", str(port), "-k", ""])
    subprocess.run(
        [
            pg_ctl, "start", "-w", "-D", str(data), "-l", str(directory / "postgres.log"),
            "-o", server_options,
        ],
        check=True, capture_output=True, text=True,
    )
    try:
        yield PostgresSettings(
            host="127.0.0.1", port=port, user=username, password=SecretStr(password), db="postgres",
        )
    finally:
        subprocess.run(
            [pg_ctl, "stop", "-m", "fast", "-w", "-D", str(data)],
            check=True, capture_output=True, text=True,
        )


@pytest.fixture(scope="session")
def alembic_config(postgres: PostgresSettings) -> Config:
    config = Config(BACKEND / "alembic.ini")
    config.attributes["postgres"] = postgres
    return config


@pytest.fixture(scope="session")
def migrated_postgres(
    postgres: PostgresSettings, alembic_config: Config,
) -> Iterator[PostgresSettings]:
    command.upgrade(alembic_config, "head")
    try:
        yield postgres
    finally:
        command.downgrade(alembic_config, "base")


@pytest.fixture
def database(migrated_postgres: PostgresSettings) -> Iterator[Connection]:
    with connect(migrated_postgres, autocommit=True) as connection:
        connection.execute("TRUNCATE users CASCADE")
        yield connection


@pytest.fixture
def settings(migrated_postgres: PostgresSettings) -> Settings:
    return Settings(
        _env_file=None,
        postgres=migrated_postgres,
        auth=AuthSettings(
            jwt_secret=SecretStr(JWT_SECRET), reset_code_secret=SecretStr(RESET_SECRET),
            forgot_min_latency_s=0.01,
        ),
        cors_origins=[ORIGIN],
        smtp=SMTPSettings(_env_file=None, host="", from_email=None),
        search_dense=False,
        media_clip_enabled=False,  # тесты не качают CLIP
    )


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
def client(
    settings: Settings, mailer: FakeMailer, database: Connection,
) -> Iterator[TestClient]:
    app = create_app(
        settings, (search_router, health_router, auth_router, users_router, history_router, demo_router), lifespan=lifespan_app,
    )
    app.state.reset_mailer = mailer
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client
