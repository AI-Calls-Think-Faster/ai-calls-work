import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan_app(app: FastAPI) -> AsyncIterator[None]:
    logger.debug("Application started")
    try:
        yield
    finally:
        logger.debug("Application stopped")
