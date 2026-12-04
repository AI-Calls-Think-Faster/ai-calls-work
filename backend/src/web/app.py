from typing import Any

from fastapi import APIRouter, FastAPI

from src.core.config import Settings


def create_app(
    settings: Settings,
    routers: tuple[APIRouter, ...],
    **params: Any,
) -> FastAPI:
    app = FastAPI(**{**settings.app.model_dump(), **params})

    for router in routers:
        app.include_router(router)

    return app
