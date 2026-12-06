from typing import Literal

from src.web.schemas.base import BaseSchemaModel


class ServiceInfo(BaseSchemaModel):
    healthy: bool = True


class SearchReadiness(ServiceInfo):
    mode: Literal["f2", "b"]
    fallback_reason: Literal["chunk_cache_mismatch"] | None = None
