import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from ivi_ml.contracts import SearchFilters, SearchQuery
from ivi_ml.llm import LLMClient, LLMResult, LLMUnavailable
from ivi_ml.query_parser import ParseResult, QueryParser

from src.services.demo_profiles import seed_demo_profiles
from src.web.app import create_app
from src.web.dependencies import get_history_repository, optional_user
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
    return ParseResult(query=query, model="fixture", cached=ctx.user_query == "уточнить")


async def unavailable_provider(self, *args, **kwargs):
    raise LLMUnavailable({})


async def checker_provider(self, *args, **kwargs):
    results = [{"key": key, "checks": []} for key in ("movie:42", "compilation:42")]
    return LLMResult(data={"results": results}, model="fixture-checker", cached=False)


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
        trace = body["trace"]
        assert trace["models"]["parser"] == "fixture"
        assert not {"embedding", "checker", "whisper", "vision"}.intersection(trace["models"])
        assert trace["retrieval_method"] == "rating" and trace["parser_cached"] is False
        assert trace["timings_ms"]["filter_ms"] >= 0
        assert not {"link_ms", "whisper_ms", "vision_ms"}.intersection(trace["timings_ms"])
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
        assert clarification["trace"]["parser_cached"] is True
        assert clarification["items"] == [] and clarification["clarification"]["question"] == "Фильм или сериал?"
        partial = client.post(text, json={"query": "Описание"}).json()
        assert partial["trace"]["retrieval_method"] == "bm25"
        assert "embedding" not in partial["trace"]["models"]
        assert partial["trace"]["timings_ms"]["rank_ms"] >= 0
        assert partial["items"] == [] and partial["empty_reason"]
        assert {it["content_type"] for it in partial["unverified_items"]} == {"film", "series"}
        assert all(it["missing"] for it in partial["unverified_items"])
        monkeypatch.setattr(LLMClient, "complete_json", checker_provider)
        checked = client.post(text, json={"query": "Описание"})
        assert checked.status_code == 200
        assert checked.json()["trace"]["models"]["checker"] == "fixture-checker"
        failed = client.post(text, json={"query": "сбой"})
        assert failed.status_code == 503 and failed.headers["X-Request-ID"]


def test_media_contract_and_upload_limit(settings):
    settings.max_upload_bytes = 16
    app = create_app(settings, (search_router,))
    app.dependency_overrides[optional_user] = lambda: None
    app.dependency_overrides[get_history_repository] = lambda: None
    with TestClient(app) as client:
        for modality, mime in (("image", "image/png"), ("audio", "audio/webm"),
                               ("audio", "audio/mp4"), ("video", "video/mp4")):
            path = "/api/v1/search/" + modality
            # без каталога (lifespan не запущен) разбор не начинается
            assert client.post(path, files={"file": ("sample", b"sample", mime)}).status_code == 503
            assert client.post(path, files={"file": ("sample", b"x" * 17, mime)}).status_code == 413
            assert client.post(path, files={"file": ("sample", b"x" * 70000, mime)}).status_code == 413
            assert client.post(path, data={"query": "тест"}).status_code == 422
        assert client.post("/api/v1/search/link", json={"url": "https://example.org/video"}).status_code == 503
        assert client.post("/api/v1/search/link", json={"url": "file:///tmp/test"}).status_code == 422


class StagedSearch:
    """Поиск-заглушка: отдаёт этапы через progress и падает на «сбой»."""

    class Response:
        def model_dump(self, mode):
            return {"query": "подборка"}

    narrowing = None

    async def execute(self, query, limit, request_id, started, profile_id, history, progress=None, *,
                      narrowing=None):
        StagedSearch.narrowing = narrowing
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


class MediaSearch:
    """Поиск-заглушка для медиа: запоминает контекст, отдаёт минимальный ответ."""
    ctx = None

    async def execute_context(self, ctx, limit, request_id, started, profile_id, history, progress=None, *,
                              media=None, shown_query=None):
        from fastapi.responses import JSONResponse  # готовый Response FastAPI не валидирует
        MediaSearch.ctx = ctx
        MediaSearch.workdir_alive = [p.exists() for p in Path(tempfile.gettempdir()).glob("ivi-video-*")]
        if progress is not None:
            progress("retrieval", {"candidates": []})
            return StagedSearch.Response()
        return JSONResponse({"query": shown_query, "input_analysis": {"modality": ctx.input_type, "steps": media.steps}})


class FakeMedia:
    def __init__(self):
        from ivi_ml.contracts import InputContext
        from ivi_ml.media import MediaAnalysis, MediaError
        self.make = lambda kind, **kw: MediaAnalysis(
            InputContext(input_type=kind, **kw), [{"kind": "vision", "label": "x", "status": "done",
                                                   "output": "o", "ms": 1}], {}, {})
        self.error = MediaError

    async def analyze_link(self, url, *, query=None, progress=None):
        if progress:
            progress("link", {"steps": []})
        if "closed" in url:
            raise self.error("Ролик закрыт или требует входа.")
        return self.make("link", media_context="Описание кадров: лаборатория", user_query=query)

    async def analyze_image(self, data, *, query=None, progress=None):
        if progress:
            progress("media", {"steps": []})
        return self.make("image", media_context="кадр " + str(len(data)))

    async def analyze_video(self, path, workdir, *, query=None, progress=None):
        assert path.read_bytes() == b"video-bytes"
        return self.make("video", extracted_text="Меня зовут Декстер")

    async def analyze_audio(self, path, workdir, *, query=None, progress=None):
        return self.make("audio", extracted_text="голос")


def test_media_endpoints_build_context_and_report_errors():
    from pydantic import SecretStr
    from src.core.config import AuthSettings, Settings, SMTPSettings
    from src.web.dependencies import get_history_repository, optional_user
    settings = Settings(_env_file=None, smtp=SMTPSettings(_env_file=None, host="", from_email=None),
                        auth=AuthSettings(jwt_secret=SecretStr("j" * 48), reset_code_secret=SecretStr("r" * 48)))
    app = create_app(settings, (search_router,))
    app.state.search = MediaSearch()
    app.state.media = FakeMedia()
    app.dependency_overrides[optional_user] = lambda: None
    app.dependency_overrides[get_history_repository] = lambda: None
    with TestClient(app) as client:
        link = client.post("/api/v1/search/link", json={"url": "https://vk.com/clip-1_2"})
        assert link.status_code == 200, link.text
        assert link.json()["query"] == "https://vk.com/clip-1_2"
        assert MediaSearch.ctx.input_type == "link" and "лаборатория" in MediaSearch.ctx.media_context
        closed = client.post("/api/v1/search/link", json={"url": "https://vk.com/closed"})
        assert closed.status_code == 422 and "закрыт" in closed.json()["detail"]
        video = client.post("/api/v1/search/video", files={"file": ("v.mp4", b"video-bytes", "video/mp4")},
                            data={"query": "что за сериал"})
        assert video.status_code == 200 and video.json()["query"] == "что за сериал"
        assert MediaSearch.ctx.extracted_text == "Меня зовут Декстер"
        image = client.post("/api/v1/search/image", files={"file": ("i.png", b"png", "image/png")})
        assert image.status_code == 200 and MediaSearch.ctx.media_context == "кадр 3"
        assert client.post("/api/v1/search/image", files={"file": ("i.txt", b"t", "text/plain")}).status_code == 415


def test_media_streams_send_media_stages_and_errors():
    import json
    from pydantic import SecretStr
    from src.core.config import AuthSettings, Settings, SMTPSettings
    from src.web.dependencies import get_history_repository, optional_user
    settings = Settings(_env_file=None, smtp=SMTPSettings(_env_file=None, host="", from_email=None),
                        auth=AuthSettings(jwt_secret=SecretStr("j" * 48), reset_code_secret=SecretStr("r" * 48)))
    app = create_app(settings, (search_router,))
    app.state.search = MediaSearch()
    app.state.media = FakeMedia()
    app.dependency_overrides[optional_user] = lambda: None
    app.dependency_overrides[get_history_repository] = lambda: None

    def events(response):
        assert response.status_code == 200, response.text
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

    before = set(Path(tempfile.gettempdir()).glob("ivi-video-*"))
    with TestClient(app) as client:
        link = events(client.post("/api/v1/search/link/stream", json={"url": "https://vk.com/clip-1_2"}))
        assert [(e["type"], e.get("stage")) for e in link] == [
            ("stage", "link"), ("stage", "retrieval"), ("result", None)]
        closed = events(client.post("/api/v1/search/link/stream", json={"url": "https://vk.com/closed"}))
        assert closed[-1]["type"] == "error" and closed[-1]["status"] == 422 and "закрыт" in closed[-1]["detail"]
        image = events(client.post("/api/v1/search/image/stream", files={"file": ("i.png", b"png", "image/png")}))
        assert [e.get("stage") for e in image] == ["media", "retrieval", None]
        video = events(client.post("/api/v1/search/video/stream",
                                   files={"file": ("v.mp4", b"video-bytes", "video/mp4")}))
        assert video[-1]["type"] == "result" and MediaSearch.ctx.extracted_text == "Меня зовут Декстер"
        assert all(MediaSearch.workdir_alive)  # файл жив, пока идёт разбор
        bad = client.post("/api/v1/search/video/stream", files={"file": ("v.txt", b"t", "text/plain")})
        assert bad.status_code == 415
    assert set(Path(tempfile.gettempdir()).glob("ivi-video-*")) == before  # временная папка убрана


def test_text_stream_passes_narrowing_answers_and_rejects_unknown_ones():
    import json
    from pydantic import SecretStr
    from src.core.config import AuthSettings, Settings, SMTPSettings
    from src.web.dependencies import get_history_repository, optional_user
    settings = Settings(_env_file=None, smtp=SMTPSettings(_env_file=None, host="", from_email=None),
                        auth=AuthSettings(jwt_secret=SecretStr("j" * 48), reset_code_secret=SecretStr("r" * 48)))
    app = create_app(settings, (search_router,))
    app.state.search = StagedSearch()
    app.dependency_overrides[optional_user] = lambda: None
    app.dependency_overrides[get_history_repository] = lambda: None
    path = "/api/v1/search/text/stream"
    with TestClient(app) as client:
        stream_events(client, "подборка")
        assert StagedSearch.narrowing is None  # без поля — вопросов сужения нет
        body = {"query": "сериал про повара", "narrowing": [{"feature": "type", "value": "compilation"},
                                                            {"feature": "genre", "value": "skip:Комедии"}]}
        with client.stream("POST", path, json=body) as response:
            assert response.status_code == 200
            [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
        assert [(a.feature, a.value) for a in StagedSearch.narrowing] == [
            ("type", "compilation"), ("genre", "skip:Комедии")]
        bad = {"query": "q", "narrowing": [{"feature": "type", "value": "сериал"}]}
        assert client.post(path, json=bad).status_code == 422
        assert client.post(path, json={"query": "q", "narrowing": [{"feature": "stop"}] * 13}).status_code == 422
