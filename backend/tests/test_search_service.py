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


def test_enrichment_description_feeds_checks_but_not_vectors():
    from src.services.ml import with_descriptions

    rows = [CatalogRow("movie", 1, "Декстер", "Коротко.", [2006], [], [], None, [], 8.0, None),
            CatalogRow("movie", 2, "Другой", "Коротко.", [2006], [], [], None, [], 8.0, None)]
    plain = load_catalog(rows, {"genres": {}})
    items = with_descriptions(plain, {"movie:1": "Эксперт по брызгам крови из Майами."})
    assert items[0].evidence_text == "Эксперт по брызгам крови из Майами."
    assert "Майами" in items[0].search_text() and items[0].doc_text() == plain[0].doc_text()
    assert items[1] is plain[1] and items[1].evidence_text == "Коротко."


def test_progress_candidates_become_catalog_cards():
    rows = [CatalogRow("movie", 42, "Фильм", "Описание", [2011], [], [], None, [], 7.0, None)]
    items = load_catalog(rows, {"genres": {}})
    parser = create_autospec(QueryParser, instance=True)
    parser.parse.return_value = ParseResult(query=SearchQuery(filters=SearchFilters()), model="test", cached=False)
    search = TextSearch(SearchService(parser, Retriever(items)), {("movie", 42): search_card(items[0])})
    history = create_autospec(HistoryRepository, instance=True, spec_set=True)
    stages = {}
    asyncio.run(search.execute("подборка", 1, "guest", perf_counter(), None, history,
                               lambda stage, data: stages.setdefault(stage, data)))
    [card] = stages["retrieval"]["candidates"]
    assert card == {"table": "movie", "id": 42, "title": "Фильм", "content_type": "film", "years": [2011],
                    "poster": None, "ivi_rating": 7.0, "age_restriction": None, "genres": [],
                    "origin_country": [], "synopsis": "Описание", "ivi_url": "https://www.ivi.ru/watch/42",
                    "matched": []}
    # У `check` candidates — число кандидатов на проверке: проходит как есть.
    search._with_cards(lambda stage, data: stages.__setitem__(stage, data))("check", {"candidates": 3})
    assert stages["check"] == {"candidates": 3}


def test_preview_parser_only_when_faster_chain_has_keys():
    from pydantic import SecretStr
    from src.core.config import Settings
    from src.services.ml import build_preview_parser

    def settings(**kw):
        return Settings.model_construct(**({"groq_api_key": SecretStr(""), "groq_api_keys": SecretStr(""),
                                            "itmai_api_key": SecretStr("k"), "itmai_api_keys": SecretStr(""),
                                            "llm_parser_models": "itmai:deepseek-v4.1-flash",
                                            "llm_preview_models": "openai/gpt-oss-120b"} | kw))

    assert build_preview_parser(settings(), {}) is None  # ключа Groq нет — превью не на чем
    assert build_preview_parser(settings(groq_api_key=SecretStr("g")), {}) is not None
    same = settings(groq_api_key=SecretStr("g"), llm_parser_models="openai/gpt-oss-120b")
    assert build_preview_parser(same, {}) is None  # основной парсер и так быстрый
    assert build_preview_parser(settings(groq_api_key=SecretStr("g"), llm_preview_models=""), {}) is None


def test_narrowing_answers_reach_ml_and_state_comes_back():
    from ivi_ml.contracts import NarrowingAnswer

    rows = [CatalogRow("movie", 42, "Фильм", "Описание", [2011], [], [], None, [], 7.0, None),
            CatalogRow("compilation", 7, "Сериал", "Описание", [2015], [], [], None, [], 7.0, None)]
    items = load_catalog(rows, {"genres": {}})
    parser = create_autospec(QueryParser, instance=True)
    parser.parse.return_value = ParseResult(query=SearchQuery(intent="identify", filters=SearchFilters()),
                                            model="test", cached=True)
    search = TextSearch(SearchService(parser, Retriever(items)),
                        {(it.table, it.id): search_card(it) for it in items})
    history = create_autospec(HistoryRepository, instance=True, spec_set=True)
    answer = NarrowingAnswer(feature="type", value="movie")
    narrowed = asyncio.run(search.execute("фильм про", 5, "r", perf_counter(), None, history, narrowing=[answer]))
    assert [(item.table, item.id) for item in narrowed.items] == [("movie", 42)]
    assert narrowed.narrowing.pool == 2 and narrowed.narrowing.remaining == 1
    assert [a.label for a in narrowed.narrowing.answers] == ["Фильм"]
    plain = asyncio.run(search.execute("фильм про", 5, "r", perf_counter(), None, history))
    assert plain.narrowing is None and len(plain.items) == 2
