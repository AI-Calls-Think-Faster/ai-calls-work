from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from src.core.config import get_settings
from src.ml.llm import LLMUnavailable
from src.web.schemas.search import TextSearchRequest
from src.web.schemas.search_response import SearchResponse
from src.web.text_search import CatalogUnavailable

search_router = APIRouter(prefix="/api/v1/search", tags=["Search"])

MediaQuery = Annotated[str | None, Form(max_length=get_settings().max_query_length)]


@search_router.post("/text")
async def search_text(payload: TextSearchRequest, request: Request) -> SearchResponse:
    try:
        return await request.app.state.text_search.search(payload.query)
    except LLMUnavailable as exc:
        raise HTTPException(status_code=503, detail="Разбор запроса временно недоступен.") from exc
    except CatalogUnavailable as exc:
        raise HTTPException(status_code=503, detail="Каталог временно недоступен.") from exc


@search_router.post("/audio")
async def search_audio(
    file: Annotated[
        UploadFile,
        File(
            description=(
                "Аудиофайл или голосовая запись: "
                "WebM/Opus (.webm, audio/webm) или MP4 (.m4a, audio/mp4)."
            )
        ),
    ],
    query: MediaQuery = None,
) -> None:
    ...


@search_router.post("/video")
async def search_video(
    file: Annotated[UploadFile, File()],
    query: MediaQuery = None,
) -> None:
    ...
