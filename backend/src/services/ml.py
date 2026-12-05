"""Подключение ML-пакета `ivi_ml` к настройкам бэкенда.

ML не читает `Settings` сам: ключи, адреса и пути передаются отсюда явно.
"""
from functools import lru_cache
from pathlib import Path

from ivi_ml.catalog import load_catalog
from ivi_ml.evidence import EvidenceChecker
from ivi_ml.llm import LLMClient, Provider
from ivi_ml.query_parser import QueryParser
from ivi_ml.retrieval import Embedder, Retriever
from ivi_ml.search import SearchService
from ivi_ml.vocab import load_vocab
from src.core.config import Settings, get_settings
from src.db import connect
from src.web.repositories.catalog import fetch_catalog

# Цепочка проверки условий. Замер 05.12 (ml/README.md): DeepSeek МАИ точнее (полнота 0,93
# против 0,45 у gpt-oss-120b при точности 0,96 / 0,87), но ~20 с на пачку; gpt-oss — запасной,
# если МАИ не ответит. На защите ключа Groq нет — его звено просто пропускается.
CHECK_MODELS = ("itmai:deepseek-v4.1-flash", "openai/gpt-oss-120b")


def build_llm(s: Settings, *, models: tuple[str, ...] | None = None, cache_dir: Path | None = None) -> LLMClient:
    """LLM-клиент по настройкам: основной API (Groq) и API МАИ под префиксом `itmai:`."""
    itmai = Provider(
        base_url=s.itmai_base_url,
        api_keys=s.itmai_keys,
        strict_schema=True,  # json_schema соблюдают и Qwen, и DeepSeek (проверено 05.12.2026)
        thinking=s.itmai_thinking,
        reasoning_budget=s.itmai_reasoning_budget,
        timeout_s=s.itmai_timeout_s,
        max_parallel=1,
        busy_wait_s=30,
    )
    return LLMClient(
        api_keys=s.llm_api_keys,
        base_url=s.llm_base_url,
        models=models or s.parser_models,
        timeout_s=s.llm_timeout_s,
        cache_dir=cache_dir,
        providers={"itmai": itmai},
    )


@lru_cache
def get_query_parser() -> QueryParser:
    s = get_settings()
    return QueryParser(build_llm(s, cache_dir=s.llm_cache_dir))


def build_search_service(
    s: Settings | None = None, *, dense: bool = False, check: bool = True,
    check_models: tuple[str, ...] | None = CHECK_MODELS,
) -> SearchService:
    """Сервис поиска по каталогу из PostgreSQL. Вызывать один раз при старте (lifespan).

    `dense=True` — гибрид BM25 + векторы bge-m3 (нужен extra `ml`; первый запуск считает
    векторы каталога ~минуты на CPU и кладёт их в `INDEX_DIR`). Без него — только BM25.
    `check=True` — смысловые условия проверяются LLM по карточкам кандидатов (`ivi_ml/evidence.py`);
    `check_models` — цепочка для проверки (по умолчанию `CHECK_MODELS`, DeepSeek МАИ первым);
    `None` — та же цепочка, что у парсера.
    """
    s = s or get_settings()
    vocab = load_vocab()
    with connect() as conn:
        items = load_catalog(fetch_catalog(conn), vocab)
    embedder = Embedder(s.embedding_model) if dense else None
    retriever = Retriever(items, embedder=embedder, index_dir=s.index_dir)
    llm = build_llm(s, cache_dir=s.llm_cache_dir)
    check_llm = build_llm(s, models=check_models, cache_dir=s.llm_cache_dir) if check_models else llm
    checker = EvidenceChecker(check_llm) if check else None
    return SearchService(QueryParser(llm, vocab), retriever, checker=checker)
