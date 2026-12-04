from fastapi import APIRouter

from src.web.schemas.health import ServiceInfo

health_router = APIRouter(prefix="/api/v1", tags=["Health"])


@health_router.get("/health")
async def health() -> ServiceInfo:
    return ServiceInfo()
