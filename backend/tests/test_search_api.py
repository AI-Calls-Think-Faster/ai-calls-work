from fastapi.testclient import TestClient
from ivi_ml.contracts import SearchFilters, SearchQuery
from ivi_ml.llm import LLMClient, LLMUnavailable
from ivi_ml.query_parser import ParseResult, QueryParser

from src.services.demo_profiles import seed_demo_profiles
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.ports.catalog import CatalogRow
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.demo_profiles import PostgresDemoProfileRepository
from src.web.routers.demo import demo_router
from src.web.routers.history import history_router
from src.web.routers.search import search_router


async def parse_fixture(self, ctx):
    if ctx.user_query == "сбой":
        raise LLMUnavailable({})
    query = SearchQuery(route="filters", filters=SearchFilters())
    if ctx.user_query == "уточнить":
        query.clarification = "Фильм или сериал?"
    if ctx.user_query == "Описание":
        query.route = "semantic"
        query.required_semantic = ["Описание"]
    return ParseResult(query=query, model="fixture", cached=False)


async def unavailable_provider(self, *args, **kwargs):
    raise LLMUnavailable({})


def test_catalog_search_and_history(settings, database, monkeypatch):
    rows = [CatalogRow(table, 42, title, "Описание", [2011], [], [], 12, ["Италия", "Франция"], 8.0, None)
            for table, title in [("movie", "А"), ("compilation", "Б")]]
    catalog = PostgresCatalogRepository(database)
    catalog.replace(rows, source_name="test", source_sha256="v1")
    seed_demo_profiles(PostgresDemoProfileRepository(database))
    settings.demo_profiles_enabled = True
    settings.search_dense = False
    monkeypatch.setattr(QueryParser, "parse", parse_fixture)
    monkeypatch.setattr(LLMClient, "complete_json", unavailable_provider)
    app = create_app(settings, (search_router, history_router, demo_router), lifespan=lifespan_app)
    with TestClient(app) as client:
        prefix = "/api/v1"
        path = prefix + "/me/watch-history"
        text = prefix + "/search/text"
        search = lambda headers: client.post(text, json={"query": " подборка "}, headers=headers)
        tokens = [client.post(prefix + f"/demo/profiles/profile-{slot}/token").json()["access_token"]
                  for slot in ("a", "b")]
        anna, maxim = [{"Authorization": "Bearer " + token} for token in tokens]
        assert client.get(path).status_code == 401
        assert search({"Authorization": "Bearer invalid"}).status_code == 401
        assert client.put(path + "/movie/999", headers=anna).status_code == 404
        for _ in range(2):
            assert client.put(path + "/movie/42", headers=anna).status_code == 204
        catalog.replace(rows, source_name="test", source_sha256="v2")
        assert len(client.get(path, headers=anna).json()["items"]) == 1
        assert client.get(path, headers=maxim).json()["items"] == []
        result = search(anna)
        body = result.json()
        assert result.status_code == 200 and result.headers["X-Request-ID"] == body["request_id"]
        assert body["trace"]["watch_history_status"] == "applied" and body["input_analysis"] is None
        assert body["query"] == "подборка" and "debug" not in body
        assert [(hit["content_type"], hit["origin_country"]) for hit in body["items"]] == [
            ("series", ["Италия", "Франция"])
        ]
        assert {it["table"] for it in search({}).json()["items"]} == {"movie", "compilation"}
        matched = client.get(prefix + "/catalog/titles", params={"q": "а"}).json()["items"]
        assert [item["title"] for item in matched] == ["А"]
        page = client.get(prefix + "/catalog/titles", params={"limit": 1}).json()
        next_page = client.get(prefix + "/catalog/titles", params={"cursor": page["next_cursor"]}).json()
        assert [p["items"][0]["key"]["table"] for p in (page, next_page)] == ["movie", "compilation"]
        assert client.get(path, headers=anna, params={"cursor": "broken"}).status_code == 422
        for _ in range(2):
            assert client.delete(path + "/movie/42", headers=anna).status_code == 204
        for payload in ({}, {"query": "   "}, {"query": "я", "limit": 21}):
            assert client.post(text, json=payload).status_code == 422
        clarification = client.post(text, json={"query": "уточнить"}).json()
        assert clarification["items"] == [] and clarification["clarification"]["question"] == "Фильм или сериал?"
        partial = client.post(text, json={"query": "Описание"}).json()
        assert partial["items"] == [] and partial["empty_reason"]
        assert {it["content_type"] for it in partial["unverified_items"]} == {"film", "series"}
        assert all(it["missing"] for it in partial["unverified_items"])
        failed = client.post(text, json={"query": "сбой"})
        assert failed.status_code == 503 and failed.headers["X-Request-ID"]


def test_media_contract_and_upload_limit(settings):
    settings.max_upload_bytes = 16
    app = create_app(settings, (search_router,))
    with TestClient(app) as client:
        for modality, mime in (("image", "image/png"), ("audio", "audio/webm"),
                               ("audio", "audio/mp4"), ("video", "video/mp4")):
            path = "/api/v1/search/" + modality
            assert client.post(path, files={"file": ("sample", b"sample", mime)}).status_code == 501
            assert client.post(path, files={"file": ("sample", b"x" * 17, mime)}).status_code == 413
            assert client.post(path, files={"file": ("sample", b"x" * 70000, mime)}).status_code == 413
            assert client.post(path, data={"query": "тест"}).status_code == 422
        assert client.post("/api/v1/search/link", json={"url": "https://example.org/video"}).status_code == 501
        assert client.post("/api/v1/search/link", json={"url": "file:///tmp/test"}).status_code == 422


class StagedSearch:
    """Поиск-заглушка: отдаёт этапы через progress и падает на «сбой»."""

    class Response:
        def model_dump(self, mode):
            return {"query": "подборка"}

    async def execute(self, query, limit, request_id, started, profile_id, history, progress=None):
        progress("parse", {"parse_ms": 5})
        if query == "сбой":
            raise LLMUnavailable({})
        progress("retrieval", {"top": ["А"]})
        return self.Response()


def stream_events(client, query):
    import json
    with client.stream("POST", "/api/v1/search/text/stream", json={"query": query}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["x-accel-buffering"] == "no" and response.headers["X-Request-ID"]
        return [json.loads(line[len("data: "):]) for line in response.iter_lines() if line.startswith("data: ")]


def test_text_stream_sends_stages_then_result_or_error():
    from pydantic import SecretStr
    from src.core.config import AuthSettings, Settings, SMTPSettings
    from src.web.dependencies import get_history_repository, optional_user
    settings = Settings(_env_file=None, smtp=SMTPSettings(_env_file=None, host="", from_email=None),
                        auth=AuthSettings(jwt_secret=SecretStr("j" * 48), reset_code_secret=SecretStr("r" * 48)))
    app = create_app(settings, (search_router,))
    app.state.search = StagedSearch()
    app.dependency_overrides[optional_user] = lambda: None
    app.dependency_overrides[get_history_repository] = lambda: None
    with TestClient(app) as client:
        events = stream_events(client, "подборка")
        assert [(e["type"], e.get("stage")) for e in events] == [
            ("stage", "parse"), ("stage", "retrieval"), ("result", None)]
        assert events[0]["parse_ms"] == 5 and events[0]["at_ms"] >= 0
        assert events[1]["top"] == ["А"] and events[2]["data"] == {"query": "подборка"}
        failed = stream_events(client, "сбой")
        assert [e["type"] for e in failed] == ["stage", "error"] and failed[1]["status"] == 503
        app.state.search = None
        assert client.post("/api/v1/search/text/stream", json={"query": "я"}).status_code == 503
