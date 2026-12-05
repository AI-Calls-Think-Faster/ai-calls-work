import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter
from typing import Protocol
from uuid import UUID

from ivi_ml.contracts import InputContext, SearchOutcome
from ivi_ml.search import Progress
from src.ports.errors import StorageUnavailable
from src.ports.history import HistoryRepository
from src.web.schemas.catalog import CatalogCard
from src.web.schemas.search import ResponseTrace, ResultItem, SearchResponse, UnverifiedItem


class SearchEngine(Protocol):
    async def search(self, ctx: InputContext, *, k: int, watched_keys: set[tuple[str, int]] | None,
                     watch_history_unavailable: bool, progress: Progress | None = None) -> SearchOutcome: ...


@dataclass(frozen=True)
class TextSearch:
    service: SearchEngine
    cards: Mapping[tuple[str, int], CatalogCard]

    async def execute(self, query: str, limit: int, request_id: str, started: float,
                      profile_id: UUID | None, history: HistoryRepository,
                      progress: Progress | None = None) -> SearchResponse:
        watched = None
        history_unavailable = False
        if profile_id is not None:
            try:
                watched = await asyncio.to_thread(history.keys, profile_id)
            except StorageUnavailable:
                history_unavailable = True
        outcome = await self.service.search(
            InputContext(input_type="text", user_query=query), k=limit,
            watched_keys=watched, watch_history_unavailable=history_unavailable, progress=progress,
        )
        items = [ResultItem(**(self.cards[(hit.table, hit.id)].model_dump() | hit.model_dump()))
                 for hit in outcome.items]
        unverified = [UnverifiedItem(**(self.cards[(hit.table, hit.id)].model_dump() | hit.model_dump()))
                      for hit in outcome.unverified_items]
        trace = ResponseTrace.model_validate(outcome.trace.model_dump())
        trace.timings_ms.total_ms = round((perf_counter() - started) * 1000)
        return SearchResponse(
            request_id=request_id, query=outcome.query, interpretation=outcome.interpretation,
            items=items, unverified_items=unverified, clarification=outcome.clarification,
            empty_reason=outcome.empty_reason, trace=trace, input_analysis=None,
        )
