from alembic import context
from sqlalchemy import URL, create_engine, pool

from src.core.config import get_settings

settings = context.config.attributes.get("postgres") or get_settings().postgres
database_url = URL.create(
    "postgresql+psycopg",
    username=settings.user,
    password=settings.password.get_secret_value() or None,
    host=settings.host,
    port=settings.port,
    database=settings.db,
    query={"connect_timeout": str(settings.connect_timeout_s)},
)


def run_offline() -> None:
    context.configure(url=database_url, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = create_engine(database_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as connection:
            # API workers and the seed command may start against the same fresh database.
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(37021205)")
            context.configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
