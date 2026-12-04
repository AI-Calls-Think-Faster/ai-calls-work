from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from src.core.config import get_settings
from src.web.schemas.search import TextSearchRequest

search_router = APIRouter(prefix="/api/v1/search", tags=["Search"])

MediaQuery = Annotated[str | None, Form(max_length=get_settings().max_query_length)]


@search_router.post("/text")
async def search_text(request: TextSearchRequest) -> None:
    ...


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
