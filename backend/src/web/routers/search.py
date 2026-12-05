import asyncio
import json
import logging
import tempfile
from pathlib import Path
from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from ivi_ml.llm import LLMUnavailable
from ivi_ml.media import MediaError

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


UPLOAD_SUFFIX = {"image": ".img", "audio": ".audio", "video": ".video"}


def check_upload(file: UploadFile, modality: str, max_bytes: int) -> None:
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(413, "Превышен лимит размера файла")
    if not file.size:
        raise HTTPException(422, "Файл пуст")
    if not (file.content_type or "").lower().startswith(modality + "/"):
        raise HTTPException(415, "Неподдерживаемый тип файла")


async def media_search(request: Request, history: HistoryStore, user: User | None, limit: int,
                       query: str | None, analyze, shown_query: str | None = None) -> SearchResponse:
    """Медиа → контекст (`analyze`) → тот же поиск, что у текста. Ошибки разбора — текстом
    пользователю: ролик закрыт, слишком длинный, нет ни речи, ни кадров."""
    search = getattr(request.app.state, "search", None)
    media = getattr(request.app.state, "media", None)
    if search is None:
        raise HTTPException(503, "Каталог поиска ещё не готов")
    if media is None:
        raise HTTPException(503, "Разбор медиа не подключён")
    request_id = request.state.request_id
    try:
        analysis = await analyze(media)
    except MediaError as error:
        raise HTTPException(error.status, str(error)) from error
    except Exception as error:
        logger.exception("Media analysis failed, request_id=%s", request_id)
        raise HTTPException(500, "Не удалось разобрать файл") from error
    logger.info("media request_id=%s type=%s steps=%s", request_id, analysis.ctx.input_type,
                [(s["kind"], s["status"], s["ms"]) for s in analysis.steps])
    try:
        return await search.execute_context(
            analysis.ctx, limit, request_id, request.state.search_started, user.id if user else None,
            history, media=analysis, shown_query=shown_query if shown_query is not None else (query or ""))
    except LLMUnavailable as error:
        logger.warning("Parser unavailable, request_id=%s", request_id)
        raise HTTPException(503, "Модель разбора запроса временно недоступна") from error
    except Exception as error:
        logger.exception("Search failed, request_id=%s", request_id)
        raise HTTPException(500, "Ошибка поискового сервиса") from error


async def upload_search(request: Request, settings, history: HistoryStore, user: User | None,
                        file: UploadFile, modality: str, query: str | None, limit: int) -> SearchResponse:
    check_upload(file, modality, settings.max_upload_bytes)
    if modality == "image":
        data = await file.read()
        return await media_search(request, history, user, limit, query,
                                  lambda m: m.analyze_image(data, query=query))
    with tempfile.TemporaryDirectory(prefix=f"ivi-{modality}-") as tmp:
        workdir = Path(tmp)
        path = workdir / ("upload" + UPLOAD_SUFFIX[modality])
        with path.open("wb") as out:
            while chunk := await file.read(1 << 20):
                out.write(chunk)
        if modality == "audio":
            analyze = lambda m: m.analyze_audio(path, workdir, query=query)  # noqa: E731
        else:
            analyze = lambda m: m.analyze_video(path, workdir, query=query)  # noqa: E731
        return await media_search(request, history, user, limit, query, analyze)


Viewer = Annotated[User | None, Depends(optional_user)]


@search_router.post("/audio", responses={415: {}, 422: {}, 503: {}})
async def search_audio(request: Request, settings: SettingsDependency, history: HistoryStore, user: Viewer,
                       file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> SearchResponse:
    """Голос → Whisper (тишина, музыка и выдуманные титры отсекаются) → поиск по тексту."""
    return await upload_search(request, settings, history, user, file, "audio", query, limit)


@search_router.post("/video", responses={415: {}, 422: {}, 503: {}})
async def search_video(request: Request, settings: SettingsDependency, history: HistoryStore, user: Viewer,
                       file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> SearchResponse:
    """Видео → кадры 1/с (тёмные, однотонные, смазанные и повторы — вон, разные — по CLIP) →
    VLM по 4 кадрам; звук → Whisper; всё вместе → парсер и поиск."""
    return await upload_search(request, settings, history, user, file, "video", query, limit)


@search_router.post("/image", responses={415: {}, 422: {}, 503: {}})
async def search_image(request: Request, settings: SettingsDependency, history: HistoryStore, user: Viewer,
                       file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> SearchResponse:
    """Скриншот → описание сцены VLM → парсер и поиск."""
    return await upload_search(request, settings, history, user, file, "image", query, limit)


@search_router.post("/link", responses={422: {}, 502: {}, 503: {}})
async def search_link(payload: LinkSearchRequest, request: Request, history: HistoryStore,
                      user: Viewer) -> SearchResponse:
    """Ролик TikTok / YouTube Shorts / VK Клипы: yt-dlp скачивает (до 3 минут), дальше как видео."""
    url = str(payload.url)
    return await media_search(request, history, user, payload.limit, payload.query,
                              lambda m: m.analyze_link(url, query=payload.query),
                              shown_query=payload.query or url)
