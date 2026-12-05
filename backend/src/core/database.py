import asyncpg

from src.core.config import PostgresSettings


async def create_auth_pool(settings: PostgresSettings) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        host=settings.host,
        port=settings.port,
        user=settings.user,
        password=settings.password.get_secret_value() or None,
        database=settings.db,
        timeout=settings.connect_timeout_s,
        min_size=0,
        max_size=settings.pool_max_size,
    )
