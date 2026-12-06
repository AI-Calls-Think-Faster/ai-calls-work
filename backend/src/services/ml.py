"""Подключение ML-пакета `ivi_ml` к настройкам бэкенда.

ML не читает `Settings` сам: ключи, адреса и пути передаются отсюда явно.
"""
import json
import logging
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from ivi_ml.catalog import CatalogItem, load_catalog
from ivi_ml.enrichment import attach_enrichment
from ivi_ml.evidence import EvidenceChecker
from ivi_ml.llm import LLMClient, Provider
from ivi_ml.media import ClipEmbedder, MediaAnalyzer, WhisperClient
from ivi_ml.query_parser import QueryParser
from ivi_ml.retrieval import Embedder, Retriever
from ivi_ml.search import SearchService
from ivi_ml.vocab import load_vocab
from src.core.config import Settings, get_settings
from src.db import connect
from src.services.embeddings import ChunkCacheMismatch, chunk_vectors
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.documents import PostgresDocumentRepository
from src.web.repositories.embeddings import PostgresEmbeddingRepository
from src.web.repositories.facts import PostgresFactRepository

logger = logging.getLogger(__name__)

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


def build_media_analyzer(s: Settings) -> MediaAnalyzer:
    """Разбор медиа: модель зрения — та же ротация ключей, что у парсера; Whisper — основной API;
    CLIP — локально на CPU. Без кэша: ответ на картинку не повторяется дословно."""
    vision = build_llm(s, models=s.vision_models) if s.vision_models else None
    whisper = WhisperClient(base_url=s.llm_base_url, api_keys=s.llm_api_keys, model=s.media_whisper_model)
    embedder = ClipEmbedder(s.media_clip_path) if s.media_clip_enabled else None
    return MediaAnalyzer(vision=vision, whisper=whisper, embedder=embedder,
                         max_duration_s=s.media_max_duration_s, cookies=s.media_ytdlp_cookies)


class CatalogEmpty(RuntimeError):
    pass


def parser_vocab(settings: Settings) -> dict[str, Any]:
    if settings.vocab_path.is_file():
        return json.loads(settings.vocab_path.read_text(encoding="utf-8"))
    return load_vocab()


@lru_cache
def get_query_parser() -> QueryParser:
    s = get_settings()
    return QueryParser(build_llm(s, cache_dir=s.llm_cache_dir), parser_vocab(s))


def with_descriptions(items: list[CatalogItem], descriptions: dict[str, str]) -> list[CatalogItem]:
    """Полное описание Иви используется для BM25, первого чанка тайтла и проверки условий."""
    return [replace(it, description=descriptions[it.key]) if it.key in descriptions else it for it in items]


@dataclass
class StartupEncoder:
    """Load model weights only once the chunk cache passes the consistency check."""

    model_name: str

    @cached_property
    def model(self) -> Embedder:
        return Embedder(self.model_name)

    def encode(self, texts: list[str]) -> np.ndarray:
        return self.model.encode(texts)


def build_search_service(
    s: Settings | None = None, *, dense: bool | None = None, check: bool = True,
    check_models: tuple[str, ...] | None = CHECK_MODELS,
) -> SearchService:
    """Сервис поиска по каталогу из PostgreSQL. Вызывать один раз при старте (lifespan).

    `dense=True` — гибрид BM25 + векторы bge-m3 (нужен extra `ml`; первый запуск считает
    векторы новых или изменённых чанков и сохраняет их в PostgreSQL). Без него — только BM25.
    `check=True` — смысловые условия проверяются LLM по карточкам кандидатов (`ivi_ml/evidence.py`);
    `check_models` — цепочка для проверки (по умолчанию `CHECK_MODELS`, DeepSeek МАИ первым);
    `None` — та же цепочка, что у парсера.
    """
    s = s or get_settings()
    dense = s.search_dense if dense is None else dense
    vocab = parser_vocab(s)
    with connect(s.postgres) as conn:
        embeddings = PostgresEmbeddingRepository(conn)
        if dense:
            embeddings.lock_catalog(s.embedding_model)
        items = load_catalog(PostgresCatalogRepository(conn).fetch_all(), vocab)
        if not items:
            raise CatalogEmpty("Каталог ещё не загружен")
        documents = PostgresDocumentRepository(conn)
        items = with_descriptions(items, documents.descriptions())
        items = attach_enrichment(items, documents.fragments(), PostgresFactRepository(conn).features())
        chunks = None
        embedder = None
        if dense:
            encoder = StartupEncoder(s.embedding_model)
            try:
                chunks = chunk_vectors(items, encoder, embeddings)
            except ChunkCacheMismatch as error:
                logger.error("F2 отключён, поиск работает в режиме B. %s", error)
            else:
                embedder = encoder.model
    retriever = Retriever(items, embedder=embedder, chunks=chunks)
    llm = build_llm(s, cache_dir=s.llm_cache_dir)
    check_llm = build_llm(s, models=check_models, cache_dir=s.llm_cache_dir) if check_models else llm
    checker = EvidenceChecker(check_llm) if check else None
    return SearchService(QueryParser(llm, vocab), retriever, checker=checker,
                         preview_parser=build_preview_parser(s, vocab))


def build_preview_parser(s: Settings, vocab: dict[str, Any]) -> QueryParser | None:
    """Быстрый черновой разбор для экрана ожидания. Не нужен, если основной парсер и так
    начинает с той же модели, или если ни у одной модели превью нет ключей."""
    models = tuple(m for m in s.preview_models if _has_keys(s, m))
    if not models or (s.parser_models and models[0] == s.parser_models[0]):
        return None
    return QueryParser(build_llm(s, models=models, cache_dir=s.llm_cache_dir), vocab)


def _has_keys(s: Settings, model: str) -> bool:
    return bool(s.itmai_keys if model.startswith("itmai:") else s.llm_api_keys)
