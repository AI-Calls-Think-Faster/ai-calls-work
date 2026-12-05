from fastapi import APIRouter, HTTPException, Request

from src.web.schemas.health import ServiceInfo

health_router = APIRouter(prefix="/api/v1", tags=["Health"])


@health_router.get("/health")
async def health() -> ServiceInfo:
    return ServiceInfo()


@health_router.get("/ready", responses={503: {"description": "Поисковый каталог загружается"}})
async def ready(request: Request) -> ServiceInfo:
    if getattr(request.app.state, "search", None) is None:
        raise HTTPException(503, "Поисковый каталог не загружен")
    return ServiceInfo()
