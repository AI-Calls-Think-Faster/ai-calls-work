from typing import Annotated

from pydantic import StringConstraints

# Контракт разбора запроса принадлежит ML-пакету (ml/ivi_ml/contracts.py), здесь — реэкспорт.
from ivi_ml.contracts import SceneDescription, SearchFilters, SearchQuery, SearchReference
from src.core.config import get_settings
from src.web.schemas.base import BaseSchemaModel

__all__ = ["SceneDescription", "SearchFilters", "SearchQuery", "SearchReference", "TextSearchRequest"]


class TextSearchRequest(BaseSchemaModel):
    query: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=get_settings().max_query_length,
        ),
    ]
