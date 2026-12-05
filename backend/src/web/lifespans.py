import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.core.database import create_auth_pool
from src.core.security import AuthSecurity, generate_token
from src.web.clients.smtp import SMTPClient
from src.web.dependencies import AuthRuntime
from src.web.repositories.postgres import PostgresAuthStore
from src.web.services.auth import AuthService
from src.web.services.password_reset import PasswordResetService
from src.web.services.rate_limit import AuthRateLimiter

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan_app(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings
    async with await create_auth_pool(settings.postgres) as pool:
        store = PostgresAuthStore(pool, settings.postgres.connect_timeout_s)
        security = AuthSecurity(settings.auth)
        dummy_hash = await security.hash_password(generate_token())
        mailer = getattr(app.state, "reset_mailer", None) or SMTPClient(settings.smtp)
        app.state.auth = AuthRuntime(
            auth=AuthService(store, settings.auth, security, dummy_hash),
            password_reset=PasswordResetService(store, settings.auth, security, mailer),
            limits=AuthRateLimiter(settings.auth),
        )
        logger.debug("Application started")
        try:
            yield
        finally:
            logger.debug("Application stopped")
