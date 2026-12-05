from typing import Literal

from pydantic import Field

from src.web.schemas.base import BaseSchemaModel


class Condition(BaseSchemaModel):
    id: str
    kind: Literal["filter", "semantic", "exclude", "preference"]
    field: str
    label: str
    value: str


class Interpretation(BaseSchemaModel):
    hard_filters: list[Condition] = Field(default_factory=list)
    semantic_conditions: list[Condition] = Field(default_factory=list)
    excluded: list[Condition] = Field(default_factory=list)
    preferences: list[Condition] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class ClarificationOption(BaseSchemaModel):
    id: str
    label: str
    refined_query: str | None = None


class Clarification(BaseSchemaModel):
    question: str
    options: list[ClarificationOption] = Field(default_factory=list)
    allow_free_text: bool = True


class Evidence(BaseSchemaModel):
    source: Literal["catalog"] = "catalog"
    title: str = "Каталог Иви"
    url: str | None = None
    quote: str | None = None


class Reason(BaseSchemaModel):
    condition_id: str | None = None
    condition_label: str
    text: str
    status: Literal["confirmed", "interpreted"]
    evidence: list[Evidence] = Field(default_factory=list)


class CatalogCard(BaseSchemaModel):
    table: Literal["movie", "compilation"]
    id: int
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


class ResultItem(CatalogCard):
    rank: int
    reason: str
    reasons: list[Reason]


class UnverifiedItem(CatalogCard):
    reasons: list[Reason]
    missing: list[str]


class TraceFilter(BaseSchemaModel):
    field: str
    label: str
    value: str


class SearchTrace(BaseSchemaModel):
    intent: Literal["recommend", "identify"]
    route: Literal["filters", "semantic", "hybrid"]
    route_reason: str
    filters_applied: list[TraceFilter]
    semantic_conditions: list[str]
    candidates_total: int
    candidates_after_filter: int
    semantic_calls: int
    watch_history_status: Literal["applied", "empty", "skipped", "unavailable"]
    excluded_watched: int
    timings_ms: dict[str, int]


class SearchResponse(BaseSchemaModel):
    request_id: str
    query: str
    interpretation: Interpretation
    clarification: Clarification | None = None
    items: list[ResultItem] = Field(default_factory=list)
    unverified_items: list[UnverifiedItem] = Field(default_factory=list)
    empty_reason: str | None = None
    trace: SearchTrace
    input_analysis: None = None
