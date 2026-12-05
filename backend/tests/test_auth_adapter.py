from asyncio import run
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.config import AuthSettings
from src.core.security import AuthSecurity
from src.web.auth_errors import AuthError, AuthFailure
from src.web.repositories.contracts import (
    AuthRepositories, PasswordResetRepository, RefreshRepository, User, UsersRepository,
)
from src.web.services.auth import AuthService


class MemoryAuthStore:
    def __init__(self) -> None:
        self.users = MagicMock(spec=UsersRepository)
        self.refresh = MagicMock(spec=RefreshRepository)
        self.reset = MagicMock(spec=PasswordResetRepository)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AuthRepositories]:
        yield AuthRepositories(self.users, self.refresh, self.reset)


def test_service_uses_replaceable_repositories_without_postgres() -> None:
    store = MemoryAuthStore()
    user = User(uuid4(), "viewer@example.com", "dummy-hash", True, 0, datetime.now(UTC))
    store.users.create.side_effect = [user, None]
    security = MagicMock(spec=AuthSecurity)
    security.hash_password = AsyncMock(return_value="dummy-hash")
    service = AuthService(store, AuthSettings(), security, "dummy-password-hash")

    assert run(service.register(user.email, "local-test-password")) == user
    with pytest.raises(AuthError) as error:
        run(service.register(user.email, "local-test-password"))
    assert error.value.failure is AuthFailure.EMAIL_EXISTS
    store.users.create.assert_awaited_with(user.email, "dummy-hash")
