from fastapi import APIRouter, HTTPException, Request

from src.web.schemas.health import SearchReadiness, ServiceInfo

health_router = APIRouter(prefix="/api/v1", tags=["Health"])


@health_router.get("/health")
async def health() -> ServiceInfo:
    return ServiceInfo()


@health_router.get("/ready", response_model_exclude_none=True, responses={503: {"description": "Поисковый каталог загружается"}})
async def ready(request: Request) -> SearchReadiness:
    search = getattr(request.app.state, "search", None)
    if search is None:
        raise HTTPException(503, "Поисковый каталог не загружен")
    if search.service.retriever.dense_index == "chunks":
        return SearchReadiness(mode="f2")
    reason = "chunk_cache_mismatch" if request.app.state.settings.search_dense else None
    return SearchReadiness(mode="b", fallback_reason=reason)
