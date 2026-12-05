"""Проверка выкладки: живой поиск через API бэкенда и доступность провайдера LLM.

    python -m scripts.check_live_search

Запускается в контейнере бэкенда после `up --wait` (workflow выкладки на dev). Падает,
если API не отдаёт контрольную карточку из дампа, идентификатор ответа расходится
с заголовком `X-Request-ID` или ни одна модель цепочки парсера не ответила без кэша.
"""
from __future__ import annotations

import asyncio
from typing import Any

import httpx
from ivi_ml.contracts import InputContext
from ivi_ml.query_parser import QueryParser

from src.core.config import Settings, get_settings
from src.services.ml import build_llm, parser_vocab
from src.web.schemas.search import SearchResponse

API_URL = "http://127.0.0.1:8000"
TITLE_QUERY = "Найди фильм «Полосатый рейс» 1961 года"
TITLE_KEY = ("movie", 19761)  # «Полосатый рейс» в дампе организаторов
THEME_QUERY = "Хочется посмотреть что-нибудь с атмосферой морских путешествий и дальних экспедиций"


class CheckFailed(RuntimeError):
    pass


async def search(client: httpx.AsyncClient, query: str) -> tuple[SearchResponse, dict[str, Any]]:
    response = await client.post("/api/v1/search/text", json={"query": query, "limit": 5})
    response.raise_for_status()
    body = response.json()
    result = SearchResponse.model_validate(body)
    if result.request_id != response.headers.get("X-Request-ID"):
        raise CheckFailed(f"request_id ответа не совпадает с X-Request-ID: {result.request_id}")
    return result, body["trace"]


def check_retrieval(trace: dict[str, Any], settings: Settings) -> str:
    """Способ отбора по трассе. Поля `retrieval_method` и `models` трасса получит
    вместе с её расширением; до этого вызов эмбеддера на запросе не проверяется."""
    method = trace.get("retrieval_method")
    if method is None:
        return "способ отбора не проверен: в трассе нет retrieval_method"
    expected = "bm25+dense" if settings.search_dense else "bm25"
    if method != expected:
        raise CheckFailed(f"ожидался отбор {expected}, получен {method}")
    if settings.search_dense and trace.get("models", {}).get("embedding") != settings.embedding_model:
        raise CheckFailed(f"в трассе не подтверждён вызов {settings.embedding_model}")
    return f"отбор {method}"


async def check_api(client: httpx.AsyncClient, settings: Settings) -> list[str]:
    title, _ = await search(client, TITLE_QUERY)
    if not any((item.table, item.id) == TITLE_KEY for item in title.items):
        raise CheckFailed(f"контрольной карточки {TITLE_KEY} нет в выдаче, request_id={title.request_id}")
    theme, trace = await search(client, THEME_QUERY)
    if not theme.items and not theme.unverified_items:
        raise CheckFailed(f"смысловой запрос вернул пустую выдачу, request_id={theme.request_id}")
    return [
        f"название: request_id={title.request_id}, карточка {TITLE_KEY} найдена",
        f"тема: request_id={theme.request_id}, {len(theme.items)} подтверждено, "
        f"{len(theme.unverified_items)} без подтверждения, {check_retrieval(trace, settings)}",
    ]


async def check_provider(settings: Settings) -> str:
    """Разбор без кэша: ответы API выше могли прийти из кэша LLM."""
    parser = QueryParser(build_llm(settings, cache_dir=None), parser_vocab(settings))
    parsed = await parser.parse(InputContext(input_type="text", user_query=TITLE_QUERY))
    return f"провайдер: {parsed.model} ответил без кэша"


async def main() -> None:
    settings = get_settings()
    async with httpx.AsyncClient(base_url=API_URL, timeout=180) as client:
        lines = await check_api(client, settings)
    lines.append(await check_provider(settings))
    for line in lines:
        print(f"OK {line}")


if __name__ == "__main__":
    asyncio.run(main())
