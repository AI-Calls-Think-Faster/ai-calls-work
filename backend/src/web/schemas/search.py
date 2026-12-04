from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from src.core.config import get_settings
from src.web.schemas.base import BaseSchemaModel


class TextSearchRequest(BaseSchemaModel):
    query: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=get_settings().max_query_length,
        ),
    ]


class SearchFilters(BaseSchemaModel):
    title: str | None = None
    content_type: Literal["movie", "compilation"] | None = None

    genres: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    origin_country: list[str] = Field(default_factory=list)

    year_from: int | None = None
    year_to: int | None = None

    age_max: int | None = None
    rating_min: float | None = None


class SearchQuery(BaseSchemaModel):
    filters: SearchFilters
    required_semantic: list[str] = Field(default_factory=list)
    excluded_semantic: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
