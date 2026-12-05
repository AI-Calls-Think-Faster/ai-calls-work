from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg

from src.ports.errors import StorageUnavailable
from src.web.repositories.contracts import AuthRepositories
from src.web.repositories.password_reset import PostgresPasswordResetRepository
from src.web.repositories.refresh_sessions import PostgresRefreshRepository
from src.web.repositories.users import PostgresUsersRepository


class PostgresAuthStore:
    def __init__(self, pool: asyncpg.Pool, acquire_timeout: float) -> None:
        self.pool = pool
        self.acquire_timeout = acquire_timeout

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AuthRepositories]:
        try:
            async with self.pool.acquire(timeout=self.acquire_timeout) as connection:
                async with connection.transaction():
                    yield AuthRepositories(
                        users=PostgresUsersRepository(connection),
                        refresh=PostgresRefreshRepository(connection),
                        reset=PostgresPasswordResetRepository(connection),
                    )
        except (
            OSError, asyncpg.PostgresConnectionError, asyncpg.CannotConnectNowError,
            asyncpg.TooManyConnectionsError, asyncpg.InvalidPasswordError,
            asyncpg.InvalidCatalogNameError, asyncpg.UndefinedTableError,
        ) as error:
            raise StorageUnavailable from error
