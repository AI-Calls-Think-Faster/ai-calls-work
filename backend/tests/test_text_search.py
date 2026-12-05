import json

import httpx
import pytest
from fastapi.testclient import TestClient

from src.core.config import Settings
from src.ml.catalog import CatalogItem
from src.ml.llm import LLMClient
from src.ml.retrieval import Retriever
from src.web.app import create_app
from src.web.routers.search import search_router
from src.web.text_search import TextSearchService


def movie(id, title, *, genres=("Комедии",), country="Франция", year=1995, synopsis="", table="movie"):
    return CatalogItem(table, id, title, synopsis, (year,), genres, (), 12, country, 7.5, None)


CATALOG = [
    movie(1, "Парижская история", synopsis="Действие фильма происходит во Франции, в Париже."),
    movie(2, "Французский рейс", synopsis="Герои покидают Францию и проводят всё лето в Канаде."),
    movie(3, "Афиша", genres=("Драмы",), country="Италия"),
    movie(4, "Каникулы", country="Италия"),
    movie(5, "Экипаж", year=1979),
    movie(6, "Экипаж", year=2016),
    movie(7, "Семейная поездка", synopsis="Семейная история. Сцен насилия нет."),
    movie(8, "Семья в дороге", synopsis="Семейная история. В дороге герои ссорятся."),
    movie(9, "Небо", year=2021, genres=("Военные",), synopsis="Лётчики-истребители ведут воздушные бои."),
    movie(10, "Высота", year=2022, table="compilation", genres=("Военные",),
          synopsis="Лётчики-истребители ведут воздушные бои."),
    movie(11, "Вираж", year=2012, table="compilation", genres=("Военные",),
          synopsis="Лётчики-истребители ведут воздушные бои."),
    movie(12, "Высший пилотаж", year=2022, genres=("Военные",),
          synopsis="Лётчики-истребители ведут воздушные бои."),
]


@pytest.fixture
def scenario():
    parsed = {}
    judgments = []
    calls = []

    def llm_response(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        name = body["response_format"]["json_schema"]["name"]
        calls.append(name)
        payload = parsed if name == "search_query" else {"judgments": judgments}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})

    llm = LLMClient(api_keys="test-key", base_url="https://example.invalid", models=["test-model"],
                    transport=httpx.MockTransport(llm_response))
    app = create_app(Settings(), (search_router,))
    app.state.text_search = TextSearchService(llm, lambda: Retriever(CATALOG))
    return TestClient(app), parsed, judgments, calls


def search(client, query):
    response = client.post("/api/v1/search/text", json={"query": query})
    assert response.status_code == 200
    return response.json()


def ids(result):
    return [item["id"] for item in result["items"]]


def test_filter_disjunction_preserves_country_genre_pairs(scenario):
    client, parsed, _, calls = scenario
    parsed["filter_alternatives"] = [
        {"origin_country": ["Франция"], "genres": ["Комедии"]},
        {"origin_country": ["Италия"], "genres": ["Драмы"]},
    ]
    parsed["filters"] = {"year_from": 1995, "year_to": 1995}
    result = search(client, "Французская комедия или итальянская драма 1995 года")
    assert set(ids(result)) <= {1, 2, 3, 7, 8} and len(ids(result)) == 3
    assert result["trace"]["candidates_after_filter"] == 5
    assert result["trace"]["route"] == "filters" and result["trace"]["semantic_calls"] == 0
    assert calls == ["search_query"]


def test_hybrid_only_returns_items_with_grounded_evidence(scenario):
    client, parsed, judgments, calls = scenario
    parsed.update(filters={"genres": ["Комедии"], "year_from": 1990, "year_to": 1999},
                  required_semantic=["действие во Франции"])
    judgments.extend([
        {"item_key": "movie:1", "condition_id": "semantic-1", "status": "confirmed",
         "quote": "Действие фильма происходит во Франции, в Париже."},
        {"item_key": "movie:2", "condition_id": "semantic-1", "status": "confirmed",
         "quote": "Действие фильма происходит во Франции."},
    ])
    result = search(client, "Комедия 90-х, действие во Франции")
    assert ids(result) == [1]
    assert any(item["id"] == 2 for item in result["unverified_items"])
    assert result["items"][0]["reasons"][-1]["evidence"][0]["quote"] == judgments[0]["quote"]
    assert calls == ["search_query", "search_evidence"]


def test_text_exclusion_respects_explicit_absence_and_missing_evidence(scenario):
    client, parsed, judgments, _ = scenario
    parsed["excluded_semantic"] = ["насилие"]
    parsed["filters"] = {"title": ""}
    parsed["required_semantic"] = ["семейная история"]
    for item_id in (7, 8):
        judgments.append({"item_key": f"movie:{item_id}", "condition_id": "semantic-1", "status": "confirmed",
                          "quote": "Семейная история."})
    judgments.append({"item_key": "movie:7", "condition_id": "exclude-1", "status": "confirmed",
                      "quote": "Сцен насилия нет."})
    result = search(client, "Семейная история без насилия")
    assert ids(result) == [7]
    assert any(item["id"] == 8 and "Без: насилие" in item["missing"] for item in result["unverified_items"])


def test_contradictory_bounds_and_ambiguous_title_request_clarification(scenario):
    client, parsed, _, _ = scenario
    parsed["filters"] = {"year_from": 2021, "year_to": 2009}
    conflicting = search(client, "После 2020, но до 2010")
    assert conflicting["clarification"] and not conflicting["items"]
    parsed["filters"] = {"title": "Экипаж"}
    ambiguous = search(client, "Найди Экипаж")
    assert not ambiguous["items"]
    assert {option["label"] for option in ambiguous["clarification"]["options"]} == {
        "Экипаж (фильм, 1979)", "Экипаж (фильм, 2016)",
    }
    parsed["filters"].update(year_from=1979, year_to=1979)
    assert ids(search(client, "Экипаж 1979 года")) == [5]


def test_hybrid_with_reference_and_filters_keeps_only_eligible_alternatives(scenario):
    client, parsed, _, _ = scenario
    parsed.update(references=[{"title": "Небо"}], filters={"year_from": 2016})
    result = search(client, "Похожее на Небо, только сериалы после 2015 года")
    assert ids(result) == [10]
    assert result["trace"]["route"] == "hybrid"


def test_unconfirmed_mandatory_condition_produces_honest_empty(scenario):
    client, parsed, _, calls = scenario
    parsed["required_semantic"] = ["вся история происходит во Франции"]
    result = search(client, "Фильм, где вся история происходит во Франции")
    assert not result["items"] and result["empty_reason"] and result["unverified_items"]
    assert calls == ["search_query", "search_evidence"]


def test_explicit_genre_exclusion_uses_catalog_without_an_evidence_call(scenario):
    client, parsed, _, calls = scenario
    parsed["filters"] = {"origin_country": ["Италия"], "excluded_genres": ["драмы"]}
    result = search(client, "Итальянское кино, исключая драмы")
    assert ids(result) == [4]
    assert result["trace"]["semantic_calls"] == 0 and calls == ["search_query"]
