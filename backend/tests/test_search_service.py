import asyncio
from time import perf_counter
from unittest.mock import create_autospec
from uuid import uuid4

from ivi_ml.catalog import load_catalog
from ivi_ml.contracts import SearchFilters, SearchQuery
from ivi_ml.query_parser import ParseResult, QueryParser
from ivi_ml.retrieval import Retriever
from ivi_ml.search import SearchService
from src.ports.catalog import CatalogRow
from src.ports.errors import StorageUnavailable
from src.ports.history import HistoryRepository
from src.services.catalog import search_card
from src.services.search import TextSearch


def test_history_outage_preserves_results_and_guest_skips_history():
    row = CatalogRow("movie", 42, "Фильм", "Описание", [2011], [], [], None, [], 7.0, None)
    items = load_catalog([row], {"genres": {}})
    parser = create_autospec(QueryParser, instance=True)
    parser.parse.return_value = ParseResult(query=SearchQuery(filters=SearchFilters()), model="test", cached=False)
    search = TextSearch(SearchService(parser, Retriever(items)), {("movie", 42): search_card(items[0])})
    history = create_autospec(HistoryRepository, instance=True, spec_set=True)
    history.keys.side_effect = StorageUnavailable
    guest = asyncio.run(search.execute("подборка", 1, "guest", perf_counter(), None, history))
    history.keys.assert_not_called()

    profile = uuid4()
    member = asyncio.run(search.execute("подборка", 1, "user", perf_counter(), profile, history))
    history.keys.assert_called_once_with(profile)
    assert guest.trace.watch_history_status == "empty"
    assert member.trace.watch_history_status == "unavailable"
    assert [(item.table, item.id) for item in member.items] == [("movie", 42)]
