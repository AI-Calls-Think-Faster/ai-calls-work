"""Проверка выкладки (scripts/check_live_search.py) без стенда: API подменён MockTransport."""
import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel

from scripts import check_live_search as check
from src.core.config import Settings


class Key(BaseModel):
    table: str
    id: int


class Response(BaseModel):
    """Нужные проверке поля ответа: полную схему проверяют тесты API."""
    request_id: str
    items: list[Key]
    unverified_items: list[Key]


def settings(dense: bool) -> Settings:
    return Settings.model_construct(search_dense=dense, embedding_model="BAAI/bge-m3")


def run_api(monkeypatch, answers: dict[str, dict], header_id=None):
    monkeypatch.setattr(check, "SearchResponse", Response)

    def handler(request: httpx.Request) -> httpx.Response:
        body = answers[json.loads(request.content)["query"]]
        return httpx.Response(200, json=body, headers={"X-Request-ID": header_id or body["request_id"]})

    async def go():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
            return await check.check_api(client, settings(dense=False))

    return asyncio.run(go())


def body(rid: str, items=(), unverified=(), trace=None) -> dict:
    return {"request_id": rid, "items": [{"table": t, "id": i} for t, i in items],
            "unverified_items": [{"table": t, "id": i} for t, i in unverified], "trace": trace or {}}


def test_api_check_passes_with_control_card_and_theme_results(monkeypatch):
    lines = run_api(monkeypatch, {
        check.TITLE_QUERY: body("r1", items=[check.TITLE_KEY]),
        check.THEME_QUERY: body("r2", unverified=[("series", 5)], trace={"retrieval_method": "bm25"}),
    })
    assert "r1" in lines[0] and "отбор bm25" in lines[1]


def test_api_check_fails_without_control_card(monkeypatch):
    with pytest.raises(check.CheckFailed, match="контрольной карточки"):
        run_api(monkeypatch, {check.TITLE_QUERY: body("r1", items=[("movie", 1)])})


def test_api_check_fails_on_empty_theme(monkeypatch):
    with pytest.raises(check.CheckFailed, match="пустую выдачу"):
        run_api(monkeypatch, {check.TITLE_QUERY: body("r1", items=[check.TITLE_KEY]),
                              check.THEME_QUERY: body("r2")})


def test_api_check_fails_on_request_id_mismatch(monkeypatch):
    with pytest.raises(check.CheckFailed, match="X-Request-ID"):
        run_api(monkeypatch, {check.TITLE_QUERY: body("r1", items=[check.TITLE_KEY])}, header_id="other")


def test_retrieval_without_extended_trace_is_reported_not_failed():
    assert "не проверен" in check.check_retrieval({}, settings(dense=True))


def test_retrieval_requires_embedder_call_in_dense_mode():
    trace = {"retrieval_method": "bm25+dense", "models": {"embedding": "BAAI/bge-m3"}}
    assert check.check_retrieval(trace, settings(dense=True)) == "отбор bm25+dense"
    with pytest.raises(check.CheckFailed, match="ожидался"):
        check.check_retrieval({"retrieval_method": "bm25"}, settings(dense=True))
    with pytest.raises(check.CheckFailed, match="вызов"):
        check.check_retrieval({"retrieval_method": "bm25+dense", "models": {}}, settings(dense=True))
