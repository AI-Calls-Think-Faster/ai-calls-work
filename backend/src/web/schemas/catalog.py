from datetime import datetime
from typing import Generic, Literal, TypeVar

from ivi_ml.contracts import CatalogTable
from src.web.schemas.base import BaseSchemaModel


class CatalogKey(BaseSchemaModel):
    table: CatalogTable
    id: int


class CatalogCard(CatalogKey):
    title: str
    content_type: Literal["film", "series"]
    years: list[int]
    poster: str | None
    ivi_rating: float | None
    age_restriction: int | None
    genres: list[str]
    origin_country: list[str]
    synopsis: str | None
    ivi_url: str | None


class CatalogTitleSuggestion(BaseSchemaModel):
    key: CatalogKey
    title: str
    content_type: Literal["film", "series"]
    years: list[int]
    poster: str | None
    origin_country: list[str]
    item: CatalogCard


class WatchHistoryEntry(CatalogCard):
    added_at: datetime


T = TypeVar("T")


class Page(BaseSchemaModel, Generic[T]):
    items: list[T]
    next_cursor: str | None
