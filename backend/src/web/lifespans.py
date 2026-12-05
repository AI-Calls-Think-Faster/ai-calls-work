import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI

from src.core.config import Settings
from src.core.database import create_auth_pool
from src.core.security import AuthSecurity, generate_token
from src.services.catalog import search_card
from src.services.ml import CatalogEmpty, build_media_analyzer, build_search_service
from src.services.search import TextSearch
from src.web.clients.smtp import SMTPClient
from src.web.dependencies import AuthRuntime
from src.web.repositories.history import PostgresHistoryRepository
from src.web.repositories.postgres import PostgresAuthStore
from src.web.services.auth import AuthService
from src.web.services.password_reset import PasswordResetService
from src.web.services.rate_limit import AuthRateLimiter

logger = logging.getLogger(__name__)


def warm_media(media) -> None:
    """CLIP скачивается и грузится в фоне: первый ролик не ждёт ~90 МБ модели."""
    embedder = media.embedder
    if embedder is None:
        return
    try:
        embedder.warm()
        logger.info("CLIP ready")
    except Exception:  # noqa: BLE001 — без CLIP кадры отбираются по цвету
        logger.exception("CLIP unavailable, frames will be selected by color")


def create_text_search(settings: Settings) -> TextSearch:
    service = build_search_service(settings, dense=settings.search_dense)
    cards = {(item.table, item.id): search_card(item) for item in service.retriever.items}
    return TextSearch(service, cards)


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
        app.state.history = PostgresHistoryRepository(settings.postgres)
        try:
            app.state.search = await asyncio.to_thread(create_text_search, settings)
        except (CatalogEmpty, psycopg.OperationalError, psycopg.errors.UndefinedTable, FileNotFoundError) as error:
            logger.warning("Search unavailable at startup (%s)", type(error).__name__)
            app.state.search = None
        app.state.media = build_media_analyzer(settings)
        warm = asyncio.create_task(asyncio.to_thread(warm_media, app.state.media))
        logger.debug("Application started")
        try:
            yield
        finally:
            warm.cancel()
            logger.debug("Application stopped")
