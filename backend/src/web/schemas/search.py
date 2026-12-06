from typing import Annotated, Literal

from pydantic import Field, HttpUrl, StringConstraints

from ivi_ml.contracts import (
    Clarification, Interpretation, NarrowingAnswer, NarrowingState, RankedTitle, SceneDescription,
    SearchFilters, SearchQuery, SearchReference, SearchTimings, SearchTrace, UnverifiedTitle,
)
from src.core.config import get_settings
from src.web.schemas.base import BaseSchemaModel
from src.web.schemas.catalog import CatalogCard

__all__ = ["SceneDescription", "SearchFilters", "SearchQuery", "SearchReference",
           "TextSearchRequest", "SearchResponse", "LinkSearchRequest"]

QueryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                            max_length=get_settings().max_query_length)]
SearchLimit = Annotated[int, Field(ge=1, le=20)]


class TextSearchRequest(BaseSchemaModel):
    query: QueryText
    limit: SearchLimit = 5
    # Ответы на вопросы сужения при поиске конкретного тайтла (ivi_ml/narrowing.py). Пустой
    # список — клиент умеет отвечать, и вопросы можно задавать; без поля вопросов сужения нет.
    narrowing: Annotated[list[NarrowingAnswer], Field(max_length=12)] | None = None


class LinkSearchRequest(BaseSchemaModel):
    url: HttpUrl
    query: QueryText | None = None
    limit: SearchLimit = 5


class ResultItem(CatalogCard, RankedTitle):
    pass


class UnverifiedItem(CatalogCard, UnverifiedTitle):
    pass


class PipelineStep(BaseSchemaModel):
    kind: Literal["link", "whisper", "vision", "llm"]
    label: str
    status: Literal["done", "skipped", "failed"]
    output: str
    ms: int | None


class InputAnalysis(BaseSchemaModel):
    modality: Literal["text", "image", "audio", "video", "link"]
    steps: list[PipelineStep]
    # Что ушло в парсер: речь из Whisper и описание кадров моделью зрения.
    extracted_text: str | None = None
    media_context: str | None = None


class ResponseTimings(SearchTimings):
    check_ms: int | None = Field(default=None, exclude_if=lambda value: value is None)
    parse_ms: int | None = Field(default=None, exclude_if=lambda value: value is None)
    retrieval_ms: int | None = Field(default=None, exclude_if=lambda value: value is None)
    semantic_ms: int | None = Field(default=None, exclude_if=lambda value: value is None)


class ResponseTrace(SearchTrace):
    timings_ms: ResponseTimings


class SearchResponse(BaseSchemaModel):
    request_id: str
    query: str
    interpretation: Interpretation
    clarification: Clarification | None
    items: list[ResultItem]
    unverified_items: list[UnverifiedItem]
    empty_reason: str | None
    narrowing: NarrowingState | None = None
    trace: ResponseTrace
    input_analysis: InputAnalysis | None
