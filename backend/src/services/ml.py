"""Подключение ML-пакета `ivi_ml` к настройкам бэкенда.

ML не читает `Settings` сам: ключи, адреса и пути передаются отсюда явно.
"""
from functools import lru_cache
from pathlib import Path

from ivi_ml.llm import LLMClient, Provider
from ivi_ml.query_parser import QueryParser
from src.core.config import Settings, get_settings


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
