from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.config import Settings
from src.db import repository_connection
from src.ports.catalog import CatalogRepository
from src.ports.history import HistoryRepository
from src.web.auth_errors import AuthError, AuthFailure
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.contracts import User
from src.web.services.auth import AuthService
from src.web.services.password_reset import PasswordResetService
from src.web.services.rate_limit import AuthRateLimiter

CSRF_HEADER = "X-CSRF-Guard"
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthRuntime:
    auth: AuthService
    password_reset: PasswordResetService
    limits: AuthRateLimiter


def get_runtime(request: Request) -> AuthRuntime:
    return cast(AuthRuntime, request.app.state.auth)


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


Runtime = Annotated[AuthRuntime, Depends(get_runtime)]
SettingsDependency = Annotated[Settings, Depends(get_app_settings)]


def require_csrf(
    request: Request, settings: SettingsDependency,
    csrf_guard: Annotated[str | None, Header(alias=CSRF_HEADER)] = None,
) -> None:
    origin = request.headers.get("Origin")
    if origin not in settings.cors_origins or csrf_guard != "1":
        raise HTTPException(403, "Источник запроса не разрешён или отсутствует CSRF-заголовок")


async def get_current_user(
    runtime: Runtime,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None:
        raise AuthError(AuthFailure.INVALID_CREDENTIALS)
    return await runtime.auth.current_user(credentials.credentials)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_catalog_repository(settings: SettingsDependency) -> Iterator[CatalogRepository]:
    with repository_connection(settings.postgres) as conn:
        yield PostgresCatalogRepository(conn)


CatalogStore = Annotated[CatalogRepository, Depends(get_catalog_repository)]


def get_history_repository(request: Request) -> HistoryRepository:
    return request.app.state.history


HistoryStore = Annotated[HistoryRepository, Depends(get_history_repository)]


async def optional_user(request: Request, runtime: Runtime,
                        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User | None:
    if credentials is not None:
        return await runtime.auth.current_user(credentials.credentials)
    if "Authorization" in request.headers:
        raise AuthError(AuthFailure.INVALID_CREDENTIALS)
    return None
