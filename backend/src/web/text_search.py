import asyncio
import time
from collections import Counter
from collections.abc import Callable, Collection
from uuid import uuid4

from starlette.concurrency import run_in_threadpool

from src.ml.catalog import CatalogItem, matches
from src.ml.evidence import Judgment, verify_conditions
from src.ml.llm import LLMClient
from src.ml.query_parser import QueryParser
from src.ml.retrieval import CatalogKey, Retriever, search_mode
from src.web.schemas.context import InputContext
from src.web.schemas.search import SearchFilters, SearchQuery
from src.web.schemas.search_response import (
    CatalogCard,
    Clarification,
    ClarificationOption,
    Condition,
    Evidence,
    Interpretation,
    Reason,
    ResultItem,
    SearchResponse,
    SearchTrace,
    TraceFilter,
    UnverifiedItem,
)


class CatalogUnavailable(Exception):
    pass


_FILTER_LABELS = {
    "title": "Название", "content_type": "Тип", "genres": "Жанры", "excluded_genres": "Исключённые жанры",
    "categories": "Категории", "origin_country": "Страна производства", "year_from": "Год от",
    "year_to": "Год до", "age_max": "Возраст до", "rating_min": "Рейтинг от",
}
_TYPE_LABELS = {"movie": "фильм", "compilation": "сериал"}
_ROUTE_REASONS = {
    "filters": "Поиск по полям каталога.",
    "semantic": "Поиск по названиям, жанрам и описаниям.",
    "hybrid": "Фильтры каталога, затем поиск по названиям, жанрам и описаниям.",
}
_RESULT_LIMIT = 3
_CHECK_LIMIT = 10


def _catalog_filters(filters: SearchFilters) -> list[Condition]:
    conditions = []
    for field, value in filters.model_dump().items():
        if value in (None, [], ""):
            continue
        label = _FILTER_LABELS[field]
        value = _TYPE_LABELS[value] if field == "content_type" else value
        display = ", ".join(value) if isinstance(value, list) else str(value)
        conditions.append(Condition(id=f"filter-{field}", kind="filter", field=field, label=label, value=display))
    return conditions


def _interpret(q: SearchQuery) -> tuple[Interpretation, dict[str, str]]:
    filters = _catalog_filters(q.filters)
    if q.filter_alternatives:
        variants = [", ".join(f"{part.label.lower()} — {part.value}" for part in _catalog_filters(variant))
                    for variant in q.filter_alternatives]
        filters.append(Condition(id="filter-alternatives", kind="filter", field="alternatives",
                                 label="Варианты фильтров", value=" или ".join(variants)))
    required = [*q.required_semantic, *(f"В ролях или в съёмочной группе: {name}" for name in q.persons)]
    if q.scene:
        required.extend(part for values in (
            q.scene.setting, [q.scene.era] if q.scene.era else [], q.scene.characters,
            q.scene.actions, q.scene.objects, q.scene.quotes,
        ) for part in values)
    semantic = [Condition(id=f"semantic-{n}", kind="semantic", field="synopsis", label=text, value=text)
                for n, text in enumerate(dict.fromkeys(required), 1)]
    excluded = [Condition(id=f"exclude-{n}", kind="exclude", field="synopsis", label=f"Без: {text}", value=text)
                for n, text in enumerate(dict.fromkeys(q.excluded_semantic), 1)]
    preferences = [Condition(id=f"preference-{n}", kind="preference", field="preference", label=text, value=text)
                   for n, text in enumerate([*q.preferences, *(f"Похоже на «{r.title}»" for r in q.references)], 1)]
    checks = {condition.id: condition.label for condition in [*semantic, *excluded]}
    return Interpretation(hard_filters=filters, semantic_conditions=semantic, excluded=excluded,
                          preferences=preferences), checks


def _card(item: CatalogItem) -> CatalogCard:
    return CatalogCard(table=item.table, id=item.id, title=item.title,
                       content_type="film" if item.table == "movie" else "series", years=list(item.years),
                       poster=item.poster, ivi_rating=item.rating, age_restriction=item.age,
                       genres=list(item.genres), origin_country=[item.country] if item.country else [],
                       synopsis=item.synopsis or None, ivi_url=item.ivi_url if item.table == "movie" else None)


def _title_options(items: list[CatalogItem]) -> Clarification:
    options = []
    counts = Counter((item.title, item.table, item.year) for item in items)
    for item in items:
        if counts[item.title, item.table, item.year] != 1:
            continue
        content_type = _TYPE_LABELS[item.table]
        year_label = f", {item.year}" if item.year is not None else ""
        year_query = f" {item.year} года" if item.year is not None else ""
        label = f"{item.title} ({content_type}{year_label})"
        options.append(ClarificationOption(id=item.key, label=label,
                                           refined_query=f"Найди именно {content_type} «{item.title}»{year_query}"))
    return Clarification(question="Какой тайтл вы ищете? Уточните год или тип.", options=options)


def _reason_from_quote(condition_id: str, label: str, judgment: Judgment, card: CatalogCard) -> Reason:
    quote = " ".join(judgment.quote.split())
    return Reason(condition_id=condition_id, condition_label=label, text=quote, status="confirmed",
                  evidence=[Evidence(quote=quote, url=card.ivi_url)])


def _catalog_reasons(item: CatalogItem, card: CatalogCard, q: SearchQuery, interpretation: Interpretation) -> list[Reason]:
    reasons = []
    for condition in interpretation.hard_filters:
        value = condition.value
        if condition.field == "alternatives":
            variant = next(group for group in q.filter_alternatives if matches(item, group))
            value = ", ".join(f"{part.label.lower()} — {part.value}" for part in _catalog_filters(variant))
        reasons.append(Reason(condition_id=condition.id, condition_label=condition.label,
                              text=f"{condition.label}: {value}", status="confirmed",
                              evidence=[Evidence(url=card.ivi_url)]))
    return reasons


def _build_results(
    candidates: list[CatalogItem], q: SearchQuery, interpretation: Interpretation, checks: dict[str, str],
    judgments: dict[tuple[str, str], Judgment],
) -> tuple[list[ResultItem], list[UnverifiedItem]]:
    items: list[ResultItem] = []
    unverified: list[UnverifiedItem] = []
    for item in candidates:
        matching = {condition_id: judgments.get((item.key, condition_id)) for condition_id in checks}
        if any(judgment and judgment.status == "refuted" for judgment in matching.values()):
            continue
        card = _card(item)
        reasons = _catalog_reasons(item, card, q, interpretation)
        missing = []
        for condition_id, label in checks.items():
            judgment = matching[condition_id]
            if judgment is None:
                missing.append(label)
            else:
                reasons.append(_reason_from_quote(condition_id, label, judgment, card))
        if missing:
            unverified.append(UnverifiedItem(**card.model_dump(), reasons=reasons, missing=missing))
        elif len(items) < _RESULT_LIMIT:
            if not reasons:
                reasons.append(Reason(condition_label="Смысловой поиск", status="interpreted",
                                      text="Совпадение по тексту каталога."))
            items.append(ResultItem(**card.model_dump(), rank=len(items) + 1, reason=reasons[-1].text, reasons=reasons))
    return items, unverified[:_RESULT_LIMIT]


class TextSearchService:
    def __init__(self, llm: LLMClient, load_retriever: Callable[[], Retriever]):
        self._llm = llm
        self._parser = QueryParser(llm)
        self._load_retriever = load_retriever
        self._retriever: Retriever | None = None
        self._catalog_lock = asyncio.Lock()

    async def _catalog(self) -> Retriever:
        if self._retriever is None:
            async with self._catalog_lock:
                if self._retriever is None:
                    self._retriever = await run_in_threadpool(self._load_retriever)
        return self._retriever

    async def search(self, text: str, *, watched_keys: Collection[CatalogKey] | None = None) -> SearchResponse:
        started = time.perf_counter()
        parsed = await self._parser.parse(InputContext(input_type="text", user_query=text))
        q = parsed.query
        interpretation, checks = _interpret(q)
        parse_ms = round((time.perf_counter() - started) * 1000)
        items: list[ResultItem] = []
        unverified: list[UnverifiedItem] = []
        clarification = Clarification(question=q.clarification) if q.clarification else None
        trace = SearchTrace(
            intent=q.intent, route=q.route, route_reason=_ROUTE_REASONS[q.route],
            filters_applied=[TraceFilter(field=c.field, label=c.label, value=c.value)
                             for c in interpretation.hard_filters],
            semantic_conditions=list(checks.values()), candidates_total=0, candidates_after_filter=0,
            semantic_calls=0, watch_history_status="empty", excluded_watched=0,
            timings_ms={"parse_ms": parse_ms},
        )
        empty_reason = None
        if clarification is None:
            retriever = await self._catalog()
            selection_started = time.perf_counter()
            found = await run_in_threadpool(retriever.search, q, k=_CHECK_LIMIT, excluded_catalog_keys=watched_keys,
                                            apply_lexical_exclusions=False)
            trace.timings_ms["retrieval_ms"] = round((time.perf_counter() - selection_started) * 1000)
            trace.candidates_total = len(retriever.items)
            for field in ("candidates_after_filter", "semantic_calls", "watch_history_status", "excluded_watched"):
                setattr(trace, field, found.trace[field])

            candidates = [hit.item for hit in found.hits]
            if search_mode(q) == "title" and len(candidates) > 1:
                clarification = _title_options(candidates)

            if clarification is None:
                judgments = await verify_conditions(self._llm, candidates, checks)
                items, unverified = _build_results(candidates, q, interpretation, checks, judgments)
                if not items:
                    empty_reason = ("Не удалось подтвердить все обязательные условия по описаниям кандидатов."
                                    if checks and candidates else "По этим условиям подходящие позиции не найдены.")

        trace.timings_ms["total_ms"] = round((time.perf_counter() - started) * 1000)
        return SearchResponse(request_id=uuid4().hex, query=text, interpretation=interpretation, trace=trace,
                              items=items, unverified_items=unverified, clarification=clarification,
                              empty_reason=empty_reason)
