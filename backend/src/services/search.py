from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter

from ivi_ml.contracts import InputContext
from ivi_ml.search import SearchService
from src.web.schemas.catalog import CatalogCard
from src.web.schemas.search import ResponseTrace, ResultItem, SearchResponse, UnverifiedItem


@dataclass(frozen=True)
class TextSearch:
    service: SearchService
    cards: Mapping[tuple[str, int], CatalogCard]

    async def execute(self, query: str, limit: int, request_id: str, started: float,
                      watched: set[tuple[str, int]] | None, history_unavailable: bool) -> SearchResponse:
        outcome = await self.service.search(
            InputContext(input_type="text", user_query=query), k=limit,
            watched_keys=watched, watch_history_unavailable=history_unavailable,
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
