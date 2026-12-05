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
    excluded_genres: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    origin_country: list[str] = Field(default_factory=list)

    year_from: int | None = None
    year_to: int | None = None

    age_max: int | None = None
    rating_min: float | None = None


class SceneDescription(BaseSchemaModel):
    """Сцена для intent=identify: что видно или слышно во фрагменте, без имён актёров."""

    setting: list[str] = Field(default_factory=list)
    era: str | None = None
    characters: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    objects: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)


class SearchReference(BaseSchemaModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    year: int | None = None
    content_type: Literal["movie", "compilation"] | None = None


class SearchQuery(BaseSchemaModel):
    # recommend — «что посмотреть», identify — «что это за фильм» по фрагменту.
    intent: Literal["recommend", "identify"] = "recommend"
    # Маршрут решает код по заполненным полям, а не модель (src/ml/query_parser.py):
    # filters — только SQL, semantic — только смысловой поиск, hybrid — SQL сужает пул.
    route: Literal["filters", "semantic", "hybrid"] = "hybrid"
    filters: SearchFilters
    filter_alternatives: list[SearchFilters] = Field(default_factory=list)
    persons: list[str] = Field(default_factory=list)
    required_semantic: list[str] = Field(default_factory=list)
    excluded_semantic: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    references: list[SearchReference] = Field(default_factory=list)
    scene: SceneDescription | None = None
    # Один уточняющий вопрос, если без ответа искать нельзя.
    clarification: str | None = None
    # Фрагменты исходного запроса, из которых взяты условия, — для трассы.
    source_phrases: list[str] = Field(default_factory=list)
