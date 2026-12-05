import asyncio
import logging
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from ivi_ml.llm import LLMUnavailable

from src.web.dependencies import HistoryStore, SettingsDependency, optional_user
from src.web.repositories.contracts import StorageUnavailable, User
from src.web.schemas.search import LinkSearchRequest, QueryText, SearchResponse, TextSearchRequest

logger = logging.getLogger(__name__)
search_router = APIRouter(prefix="/api/v1/search", tags=["Search"])
MediaQuery = Annotated[QueryText | None, Form()]
MediaLimit = Annotated[int, Form(ge=1, le=20)]


@search_router.post("/text", responses={503: {"description": "Каталог или модель недоступны"}})
async def search_text(payload: TextSearchRequest, request: Request, history: HistoryStore,
                      user: Annotated[User | None, Depends(optional_user)]) -> SearchResponse:
    search = request.app.state.search
    if search is None:
        raise HTTPException(503, "Каталог поиска ещё не готов")
    watched = None
    unavailable = False
    if user is not None:
        try:
            watched = await asyncio.to_thread(history.keys, user.id)
        except StorageUnavailable:
            unavailable = True
    try:
        return await search.execute(payload.query, payload.limit, request.state.request_id,
                                    request.state.search_started, watched, unavailable)
    except LLMUnavailable as error:
        logger.warning("Parser unavailable, request_id=%s", request.state.request_id)
        raise HTTPException(503, "Модель разбора запроса временно недоступна") from error
    except Exception as error:
        logger.exception("Search failed, request_id=%s", request.state.request_id)
        raise HTTPException(500, "Ошибка поискового сервиса") from error


def media_pending(file: UploadFile, modality: str, max_bytes: int) -> NoReturn:
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(413, "Превышен лимит размера файла")
    if not file.size:
        raise HTTPException(422, "Файл пуст")
    if not (file.content_type or "").lower().startswith(modality + "/"):
        raise HTTPException(415, "Неподдерживаемый тип файла")
    raise HTTPException(501, "Обработка медиа ещё не подключена")


@search_router.post("/audio", status_code=501)
async def search_audio(settings: SettingsDependency, file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> None:
    media_pending(file, "audio", settings.max_upload_bytes)


@search_router.post("/video", status_code=501)
async def search_video(settings: SettingsDependency, file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> None:
    media_pending(file, "video", settings.max_upload_bytes)


@search_router.post("/image", status_code=501)
async def search_image(settings: SettingsDependency, file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> None:
    media_pending(file, "image", settings.max_upload_bytes)


@search_router.post("/link", status_code=501)
async def search_link(payload: LinkSearchRequest) -> None:
    raise HTTPException(501, "Обработка видеоссылок ещё не подключена")
