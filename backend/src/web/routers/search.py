import asyncio
import json
import logging
from time import perf_counter
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from ivi_ml.llm import LLMUnavailable

from src.web.dependencies import HistoryStore, SettingsDependency, optional_user
from src.web.repositories.contracts import User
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
    try:
        return await search.execute(payload.query, payload.limit, request.state.request_id,
                                    request.state.search_started, user.id if user else None, history)
    except LLMUnavailable as error:
        logger.warning("Parser unavailable, request_id=%s", request.state.request_id)
        raise HTTPException(503, "Модель разбора запроса временно недоступна") from error
    except Exception as error:
        logger.exception("Search failed, request_id=%s", request.state.request_id)
        raise HTTPException(500, "Ошибка поискового сервиса") from error


@search_router.post("/text/stream", response_class=StreamingResponse,
                    responses={200: {"content": {"text/event-stream": {}},
                                     "description": "События SSE: stage (этап готов), затем result или error"},
                               503: {"description": "Каталог ещё не готов"}})
async def search_text_stream(payload: TextSearchRequest, request: Request, history: HistoryStore,
                             user: Annotated[User | None, Depends(optional_user)]) -> StreamingResponse:
    """Тот же поиск, что /text, но ход виден по мере работы: stage после разбора, отбора и
    перед проверкой условий; result — тот же SearchResponse; error — {status, detail}."""
    search = request.app.state.search
    if search is None:
        raise HTTPException(503, "Каталог поиска ещё не готов")
    started = request.state.search_started
    request_id = request.state.request_id
    events: asyncio.Queue[dict | None] = asyncio.Queue()

    def progress(stage: str, data: dict) -> None:
        at_ms = round((perf_counter() - started) * 1000)
        events.put_nowait({"type": "stage", "stage": stage, "at_ms": at_ms, **data})

    async def run() -> None:
        try:
            response = await search.execute(payload.query, payload.limit, request_id, started,
                                            user.id if user else None, history, progress)
            events.put_nowait({"type": "result", "data": response.model_dump(mode="json")})
        except LLMUnavailable:
            logger.warning("Parser unavailable, request_id=%s", request_id)
            events.put_nowait({"type": "error", "status": 503,
                               "detail": "Модель разбора запроса временно недоступна"})
        except Exception:
            logger.exception("Search failed, request_id=%s", request_id)
            events.put_nowait({"type": "error", "status": 500, "detail": "Ошибка поискового сервиса"})
        finally:
            events.put_nowait(None)

    async def stream():
        task = asyncio.create_task(run())
        try:
            while (event := await events.get()) is not None:
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        finally:
            task.cancel()  # клиент ушёл — не жжём модель впустую

    # X-Accel-Buffering: nginx фронта иначе копит ответ и отдаёт этапы разом в конце.
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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
