"""Контракты ML-конвейера: вход разбора (`InputContext`), его результат (`SearchQuery`) и ядро ответа (`SearchOutcome`).

Схема на диаграмме архитектуры: LLM → JSON → `model_validate`. Бэкенд импортирует эти
модели отсюда (реэкспорт в `backend/src/web/schemas`), а ML не зависит от бэкенда.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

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
    # Явный запрет жанра («без ужасов»): тайтл без жанров тоже не проходит — не доказано, что не ужасы.
    excluded_genres: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    origin_country: list[str] = Field(default_factory=list)

    year_from: int | None = None
    year_to: int | None = None

    age_max: int | None = None
    rating_min: float | None = None
    duration_max_minutes: int | None = Field(default=None, gt=0)
    season_count_max: int | None = Field(default=None, gt=0)
    episode_count_max: int | None = Field(default=None, gt=0)
    bingeable_tag: bool | None = None
    short_episodes_tag: bool | None = None
    based_on_true_events: bool | None = None
    complexity: Literal["simple", "moderate", "complex"] | None = None
    actors: list[str] = Field(default_factory=list)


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
    # Явное «или» между группами фильтров: «французская комедия или итальянская драма» —
    # две группы; тайтл проходит, если выполнены `filters` и хотя бы одна группа.
    filter_alternatives: list[SearchFilters] = Field(default_factory=list)
    persons: list[str] = Field(default_factory=list)
    required_semantic: list[str] = Field(default_factory=list)
    excluded_semantic: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    references: list[SearchReference] = Field(default_factory=list)
    scene: SceneDescription | None = None
    # Только identify: тайтлы, которые модель узнала по пересказу («Декстер»). Подсказка для
    # отбора, не ответ: карточку всё равно проверяют по описанию каталога.
    recognized_titles: list[str] = Field(default_factory=list)
    # Один уточняющий вопрос, если без ответа искать нельзя.
    clarification: str | None = None
    # Фрагменты исходного запроса, из которых взяты условия, — для трассы.
    source_phrases: list[str] = Field(default_factory=list)


# --- Ядро ответа поиска ---------------------------------------------------------------
# Зеркало `frontend/src/api/types.ts` без полей карточки: ML отдаёт тайтлы ключом
# (table, id), а бэкенд дополняет их карточкой каталога, `request_id` и `input_analysis`.

ConditionKind = Literal["filter", "semantic", "exclude", "preference"]
CatalogTable = Literal["movie", "compilation"]
WatchHistoryStatus = Literal["applied", "empty", "skipped", "unavailable"]


class Condition(ContractModel):
    id: str
    kind: ConditionKind
    field: str
    label: str
    value: str
    source_phrase: str | None = None


class Interpretation(ContractModel):
    hard_filters: list[Condition] = Field(default_factory=list)
    semantic_conditions: list[Condition] = Field(default_factory=list)
    excluded: list[Condition] = Field(default_factory=list)
    preferences: list[Condition] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class ClarificationOption(ContractModel):
    id: str
    label: str
    refined_query: str | None = None


class Clarification(ContractModel):
    question: str
    options: list[ClarificationOption] = Field(default_factory=list)
    allow_free_text: bool = True


class Evidence(ContractModel):
    source: Literal["catalog", "enrichment"]
    title: str
    url: str | None = None
    quote: str | None = None


class Reason(ContractModel):
    condition_id: str | None = None
    condition_label: str
    text: str
    # confirmed — условие подтверждено полем каталога или фактом; interpreted — совпадение
    # по смыслу описания, фактом не проверено.
    status: Literal["confirmed", "interpreted"]
    evidence: list[Evidence] = Field(default_factory=list)


class RankedTitle(ContractModel):
    table: CatalogTable
    id: int
    rank: int
    reason: str
    reasons: list[Reason] = Field(default_factory=list)


class UnverifiedTitle(ContractModel):
    table: CatalogTable
    id: int
    reasons: list[Reason] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


class TraceFilter(ContractModel):
    field: str
    label: str
    value: str


def _omitted() -> Any:
    """Необязательное поле трассы: в ответе его нет, если этап не выполнялся."""
    return Field(default=None, exclude_if=lambda value: value is None)


class SearchTimings(ContractModel):
    parse_ms: int | None = None
    retrieval_ms: int | None = None
    filter_ms: int | None = _omitted()   # фильтры, история, исключения — часть retrieval_ms
    semantic_ms: int | None = None
    rank_ms: int | None = _omitted()     # слияние списков (RRF) и сортировка — часть retrieval_ms
    # Разбор медиа до текстового поиска: заполняет бэкенд, ML их не знает.
    link_ms: int | None = _omitted()
    whisper_ms: int | None = _omitted()
    vision_ms: int | None = _omitted()
    total_ms: int


class SearchModels(ContractModel):
    """Какие модели реально отработали на запросе (кэш тоже считается: см. parser_cached)."""
    parser: str
    embedding: str | None = _omitted()   # только если запрос кодировался в вектор
    checker: str | None = _omitted()     # проверка условий по карточкам; несколько — через запятую
    whisper: str | None = _omitted()     # заполняет бэкенд
    vision: str | None = _omitted()      # заполняет бэкенд


RetrievalMethod = Literal["rating", "bm25", "dense", "bm25+dense", "none"]


class SearchTrace(ContractModel):
    intent: Literal["recommend", "identify"]
    route: Literal["filters", "semantic", "hybrid"]
    route_reason: str
    filters_applied: list[TraceFilter] = Field(default_factory=list)
    semantic_conditions: list[str] = Field(default_factory=list)
    candidates_total: int
    candidates_after_filter: int
    # Векторизация запроса + вызовы проверки условий (и из кэша). Какие модели — в `models`.
    semantic_calls: int
    watch_history_status: WatchHistoryStatus
    excluded_watched: int
    timings_ms: SearchTimings
    models: SearchModels
    parser_cached: bool               # разбор взят из кэша LLM, провайдер не вызывался
    # rating — без смыслового текста; bm25 / dense / bm25+dense — какие списки слиты; none — ни одного.
    retrieval_method: RetrievalMethod


class SearchOutcome(ContractModel):
    """Ответ ML на один запрос; `debug` — для логов и замеров, во фронт не уходит."""

    query: str
    interpretation: Interpretation
    clarification: Clarification | None = None
    items: list[RankedTitle] = Field(default_factory=list)
    unverified_items: list[UnverifiedTitle] = Field(default_factory=list)
    empty_reason: str | None = None
    trace: SearchTrace
    debug: dict[str, Any] = Field(default_factory=dict)
