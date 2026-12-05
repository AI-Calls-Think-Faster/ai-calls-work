import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

import psycopg
from fastapi import FastAPI

from src.core.config import PostgresSettings, get_settings
from src.db import connect
from src.ml.catalog import load_catalog
from src.ml.llm import LLMClient
from src.ml.retrieval import Retriever
from src.ml.vocab import load_vocab
from src.web.repositories.catalog import fetch_catalog
from src.web.text_search import CatalogUnavailable, TextSearchService

logger = logging.getLogger(__name__)


def _load_retriever(postgres: PostgresSettings) -> Retriever:
    try:
        with connect(postgres) as connection:
            rows = fetch_catalog(connection)
    except psycopg.Error as exc:
        raise CatalogUnavailable from exc
    if not rows:
        raise CatalogUnavailable
    return Retriever(load_catalog(rows, load_vocab()))


@asynccontextmanager
async def lifespan_app(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    llm = LLMClient(api_keys=settings.llm_api_keys, base_url=settings.llm_base_url, models=settings.parser_models,
                    timeout_s=settings.llm_timeout_s, cache_dir=settings.llm_cache_dir)
    app.state.text_search = TextSearchService(llm, partial(_load_retriever, settings.postgres))
    logger.debug("Application started")
    try:
        yield
    finally:
        logger.debug("Application stopped")
