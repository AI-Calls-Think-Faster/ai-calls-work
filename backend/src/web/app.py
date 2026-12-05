from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from src.core.config import Settings
from src.web.auth_errors import AuthError
from src.web.auth_http import (
    auth_error_handler, storage_error_handler, validation_error_handler,
)
from src.web.dependencies import CSRF_HEADER
from src.web.repositories.contracts import StorageUnavailable
from src.web.search_http import SearchRequestMiddleware


def create_app(
    settings: Settings,
    routers: tuple[APIRouter, ...],
    **params: Any,
) -> FastAPI:
    app = FastAPI(**{**settings.app.model_dump(), **params})

    app.state.settings = settings
    app.add_middleware(SearchRequestMiddleware, max_upload_bytes=settings.max_upload_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        expose_headers=["X-Request-ID", "Server-Timing"],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", CSRF_HEADER],
    )
    app.add_exception_handler(AuthError, auth_error_handler)
    app.add_exception_handler(StorageUnavailable, storage_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)

    for router in routers:
        app.include_router(router)

    return app
