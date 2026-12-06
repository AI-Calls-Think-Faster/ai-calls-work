import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Protocol
from uuid import UUID

from ivi_ml.contracts import InputContext, NarrowingAnswer, SearchOutcome
from ivi_ml.media import MediaAnalysis
from ivi_ml.search import Progress
from src.ports.errors import StorageUnavailable
from src.ports.history import HistoryRepository
from src.web.schemas.catalog import CatalogCard
from src.web.schemas.search import InputAnalysis, ResponseTrace, ResultItem, SearchResponse, UnverifiedItem


class SearchEngine(Protocol):
    async def search(self, ctx: InputContext, *, k: int, watched_keys: set[tuple[str, int]] | None,
                     watch_history_unavailable: bool, progress: Progress | None = None,
                     narrowing: Sequence[NarrowingAnswer] | None = None) -> SearchOutcome: ...


@dataclass(frozen=True)
class TextSearch:
    service: SearchEngine
    cards: Mapping[tuple[str, int], CatalogCard]

    async def execute(self, query: str, limit: int, request_id: str, started: float,
                      profile_id: UUID | None, history: HistoryRepository,
                      progress: Progress | None = None, *,
                      narrowing: Sequence[NarrowingAnswer] | None = None) -> SearchResponse:
        return await self.execute_context(
            InputContext(input_type="text", user_query=query), limit, request_id, started,
            profile_id, history, progress, narrowing=narrowing)

    async def execute_context(self, ctx: InputContext, limit: int, request_id: str, started: float,
                              profile_id: UUID | None, history: HistoryRepository,
                              progress: Progress | None = None, *,
                              media: MediaAnalysis | None = None, shown_query: str | None = None,
                              narrowing: Sequence[NarrowingAnswer] | None = None,
                              ) -> SearchResponse:
        """Поиск по готовому контексту. `media` — разбор ролика/кадра/голоса: его шаги,
        модели и время попадают в трассу и `input_analysis`. `narrowing` — ответы на вопросы
        сужения; None — вопросов сужения не задавать."""
        watched = None
        history_unavailable = False
        if profile_id is not None:
            try:
                watched = await asyncio.to_thread(history.keys, profile_id)
            except StorageUnavailable:
                history_unavailable = True
        outcome = await self.service.search(
            ctx, k=limit, watched_keys=watched, watch_history_unavailable=history_unavailable,
            progress=self._with_cards(progress), narrowing=narrowing,
        )
        items = [ResultItem(**(self.cards[(hit.table, hit.id)].model_dump() | hit.model_dump()))
                 for hit in outcome.items]
        unverified = [UnverifiedItem(**(self.cards[(hit.table, hit.id)].model_dump() | hit.model_dump()))
                      for hit in outcome.unverified_items]
        trace_data = outcome.trace.model_dump()
        evidence = outcome.debug.get("evidence")
        if evidence is not None:
            trace_data["timings_ms"]["check_ms"] = evidence.get("latency_ms")
        analysis = None
        if media is not None:
            trace_data["models"] = trace_data["models"] | media.models
            trace_data["timings_ms"] = trace_data["timings_ms"] | {
                k: v for k, v in media.timings.items() if k in ("link_ms", "whisper_ms", "vision_ms")}
            analysis = InputAnalysis(modality=ctx.input_type, steps=media.steps,
                                     extracted_text=ctx.extracted_text, media_context=ctx.media_context)
        trace = ResponseTrace.model_validate(trace_data)
        trace.timings_ms.total_ms = round((perf_counter() - started) * 1000)
        return SearchResponse(
            request_id=request_id, query=shown_query if shown_query is not None else outcome.query,
            interpretation=outcome.interpretation,
            items=items, unverified_items=unverified, clarification=outcome.clarification,
            empty_reason=outcome.empty_reason, narrowing=outcome.narrowing, trace=trace, input_analysis=analysis,
        )

    def _with_cards(self, progress: Progress | None) -> Progress | None:
        """Кандидаты отбора (стадии `preview`/`retrieval`) — карточками каталога: постер,
        тип, рейтинг и возраст нужны экрану ожидания, а в ML-индексе их нет."""
        if progress is None:
            return None

        def emit(stage: str, data: dict) -> None:
            # У `check` поле `candidates` — число кандидатов на проверке, его не трогаем.
            if isinstance(data.get("candidates"), list):
                data = data | {"candidates": [self._candidate(c) for c in data["candidates"]]}
            progress(stage, data)
        return emit

    def _candidate(self, raw: dict) -> dict:
        card = self.cards.get((raw["table"], raw["id"]))
        if card is None:
            return raw
        # `matched` — условия каталога, которые тайтл уже выполняет: считает ML, карточка не знает.
        return card.model_dump(include=CANDIDATE_FIELDS) | {k: raw[k] for k in ("matched",) if k in raw}


# Описание, страна и жанры — для плашки тайтла: его можно выбрать из ленты, не дожидаясь конца поиска.
CANDIDATE_FIELDS = {"table", "id", "title", "content_type", "years", "poster", "ivi_rating", "age_restriction",
                    "genres", "origin_country", "synopsis", "ivi_url"}
