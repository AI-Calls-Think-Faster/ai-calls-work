"""Контракты ML-конвейера: вход разбора (`InputContext`) и его результат (`SearchQuery`).

Схема на диаграмме архитектуры: LLM → JSON → `model_validate`. Бэкенд импортирует эти
модели отсюда (реэкспорт в `backend/src/web/schemas`), а ML не зависит от бэкенда.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class ContractModel(BaseModel):
    # Те же правила, что у схем бэкенда: лишние поля — ошибка, а не тихий пропуск.
    model_config = ConfigDict(
        from_attributes=True,
        validate_assignment=True,
        populate_by_name=True,
        extra="forbid",
    )


class InputContext(ContractModel):
    input_type: Literal["text", "audio", "video", "image", "link"]

    user_query: str | None = None
    extracted_text: str | None = None
    media_context: str | None = None


class SearchFilters(ContractModel):
    title: str | None = None
    content_type: Literal["movie", "compilation"] | None = None

    genres: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    origin_country: list[str] = Field(default_factory=list)

    year_from: int | None = None
    year_to: int | None = None

    age_max: int | None = None
    rating_min: float | None = None


class SceneDescription(ContractModel):
    """Сцена для intent=identify: что видно или слышно во фрагменте, без имён актёров."""

    setting: list[str] = Field(default_factory=list)
    era: str | None = None
    characters: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    objects: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)


class SearchReference(ContractModel):
    """Тайтл-образец для «похожее на „Небо“»: сам в выдачу не попадает, его описание уходит в смысловой запрос."""

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    year: int | None = None
    content_type: Literal["movie", "compilation"] | None = None


class SearchQuery(ContractModel):
    # recommend — «что посмотреть», identify — «что это за фильм» по фрагменту.
    intent: Literal["recommend", "identify"] = "recommend"
    # Маршрут решает код по заполненным полям, а не модель (ivi_ml/query_parser.py):
    # filters — только SQL, semantic — только смысловой поиск, hybrid — SQL сужает пул.
    route: Literal["filters", "semantic", "hybrid"] = "hybrid"
    filters: SearchFilters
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
