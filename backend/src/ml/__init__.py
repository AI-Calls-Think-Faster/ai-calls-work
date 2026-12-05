"""ML-часть поиска: LLM-клиент с ротацией моделей и разбор запроса."""
from functools import lru_cache

from src.core.config import get_settings
from src.ml.llm import LLMClient
from src.ml.query_parser import QueryParser


@lru_cache
def get_query_parser() -> QueryParser:
    s = get_settings()
    llm = LLMClient(
        api_key=s.groq_api_key.get_secret_value(),
        base_url=s.llm_base_url,
        models=s.parser_models,
        timeout_s=s.llm_timeout_s,
        cache_dir=s.llm_cache_dir,
    )
    return QueryParser(llm)
