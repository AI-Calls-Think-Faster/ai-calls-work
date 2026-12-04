from src.web.schemas.base import BaseSchemaModel


class ServiceInfo(BaseSchemaModel):
    healthy: bool = True
