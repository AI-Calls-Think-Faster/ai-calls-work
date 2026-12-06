import asyncio
import json
import logging
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from time import perf_counter
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from ivi_ml.llm import LLMUnavailable
from ivi_ml.media import MediaError
from ivi_ml.search import Progress
from starlette.background import BackgroundTask

from src.web.dependencies import HistoryStore, SettingsDependency, optional_user
from src.web.repositories.contracts import User
from src.web.schemas.search import LinkSearchRequest, QueryText, SearchResponse, TextSearchRequest

logger = logging.getLogger(__name__)
search_router = APIRouter(prefix="/api/v1/search", tags=["Search"])
MediaQuery = Annotated[QueryText | None, Form()]
MediaLimit = Annotated[int, Form(ge=1, le=20)]
Viewer = Annotated[User | None, Depends(optional_user)]
# Разбор медиа: (анализатор, progress) → MediaAnalysis.
Analyze = Callable[[Any, Progress | None], Awaitable[Any]]
STREAM_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"text/event-stream": {}},
          "description": "События SSE: stage (этап готов), затем result (SearchResponse) или error {status, detail}"},
    503: {"description": "Каталог или разбор медиа ещё не готовы"},
}


def search_engine(request: Request):
    search = getattr(request.app.state, "search", None)
    if search is None:
        raise HTTPException(503, "Каталог поиска ещё не готов")
    return search


def media_engines(request: Request):
    search = search_engine(request)
    media = getattr(request.app.state, "media", None)
    if media is None:
        raise HTTPException(503, "Разбор медиа не подключён")
    return search, media


async def text_search(request: Request, search, payload: TextSearchRequest, user: User | None,
                      history: HistoryStore, progress: Progress | None = None) -> SearchResponse:
    request_id = request.state.request_id
    try:
        return await search.execute(payload.query, payload.limit, request_id, request.state.search_started,
                                    user.id if user else None, history, progress, narrowing=payload.narrowing)
    except LLMUnavailable as error:
        logger.warning("Parser unavailable, request_id=%s", request_id)
        raise HTTPException(503, "Модель разбора запроса временно недоступна") from error
    except Exception as error:
        logger.exception("Search failed, request_id=%s", request_id)
        raise HTTPException(500, "Ошибка поискового сервиса") from error


def event_stream(request: Request, work: Callable[[Progress], Awaitable[SearchResponse]],
                 cleanup: Callable[[], None] | None = None) -> StreamingResponse:
    """Поиск как SSE: stage по мере готовности этапов, затем result или error {status, detail}.
    `cleanup` — уборка загруженного файла, когда поиск закончился или клиент ушёл."""
    started = request.state.search_started
    events: asyncio.Queue[dict | None] = asyncio.Queue()

    def progress(stage: str, data: dict) -> None:
        at_ms = round((perf_counter() - started) * 1000)
        events.put_nowait({"type": "stage", "stage": stage, "at_ms": at_ms, **data})

    async def run() -> None:
        try:
            response = await work(progress)
            events.put_nowait({"type": "result", "data": response.model_dump(mode="json")})
        except HTTPException as error:
            events.put_nowait({"type": "error", "status": error.status_code, "detail": error.detail})
        except Exception:
            logger.exception("Search stream failed, request_id=%s", request.state.request_id)
            events.put_nowait({"type": "error", "status": 500, "detail": "Ошибка поискового сервиса"})
        finally:
            events.put_nowait(None)
            if cleanup is not None:
                cleanup()

    async def stream():
        task = asyncio.create_task(run())
        try:
            while (event := await events.get()) is not None:
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        finally:
            task.cancel()  # клиент ушёл — не жжём модель впустую

    # X-Accel-Buffering: nginx фронта иначе копит ответ и отдаёт этапы разом в конце.
    # background — уборка и на случай, если клиент ушёл до первого события.
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                             background=BackgroundTask(cleanup) if cleanup is not None else None)


@search_router.post("/text", responses={503: {"description": "Каталог или модель недоступны"}})
async def search_text(payload: TextSearchRequest, request: Request, history: HistoryStore,
                      user: Viewer) -> SearchResponse:
    return await text_search(request, search_engine(request), payload, user, history)


@search_router.post("/text/stream", response_class=StreamingResponse, responses=STREAM_RESPONSES)
async def search_text_stream(payload: TextSearchRequest, request: Request, history: HistoryStore,
                             user: Viewer) -> StreamingResponse:
    """Тот же поиск, что /text, но ход виден по мере работы: preview (черновые кандидаты
    быстрой модели), parse, retrieval (кандидаты на проверку), check; затем result."""
    search = search_engine(request)
    return event_stream(request, lambda progress: text_search(request, search, payload, user, history, progress))


UPLOAD_SUFFIX = {"image": ".img", "audio": ".audio", "video": ".video"}


def check_upload(file: UploadFile, modality: str, max_bytes: int) -> None:
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(413, "Превышен лимит размера файла")
    if not file.size:
        raise HTTPException(422, "Файл пуст")
    if not (file.content_type or "").lower().startswith(modality + "/"):
        raise HTTPException(415, "Неподдерживаемый тип файла")


async def media_search(request: Request, search, media, history: HistoryStore, user: User | None, limit: int,
                       query: str | None, analyze: Analyze, shown_query: str | None = None,
                       progress: Progress | None = None) -> SearchResponse:
    """Медиа → контекст (`analyze`) → тот же поиск, что у текста. Ошибки разбора — текстом
    пользователю: ролик закрыт, слишком длинный, нет ни речи, ни кадров."""
    request_id = request.state.request_id
    try:
        analysis = await analyze(media, progress)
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
            history, progress, media=analysis,
            shown_query=shown_query if shown_query is not None else (query or ""))
    except LLMUnavailable as error:
        logger.warning("Parser unavailable, request_id=%s", request_id)
        raise HTTPException(503, "Модель разбора запроса временно недоступна") from error
    except Exception as error:
        logger.exception("Search failed, request_id=%s", request_id)
        raise HTTPException(500, "Ошибка поискового сервиса") from error


async def save_upload(file: UploadFile, modality: str,
                      query: str | None) -> tuple[Analyze, Callable[[], None] | None]:
    """Проверить и сохранить файл до ответа: в потоковом режиме загрузка закрывается раньше,
    чем закончится разбор. Возвращает разбор и уборку временной папки."""
    if modality == "image":
        data = await file.read()
        return (lambda m, progress: m.analyze_image(data, query=query, progress=progress)), None
    workdir = Path(tempfile.mkdtemp(prefix=f"ivi-{modality}-"))

    def cleanup() -> None:
        shutil.rmtree(workdir, ignore_errors=True)

    path = workdir / ("upload" + UPLOAD_SUFFIX[modality])
    try:
        with path.open("wb") as out:
            while chunk := await file.read(1 << 20):
                out.write(chunk)
    except BaseException:
        cleanup()
        raise
    method = "analyze_audio" if modality == "audio" else "analyze_video"
    return (lambda m, progress: getattr(m, method)(path, workdir, query=query, progress=progress)), cleanup


async def upload_search(request: Request, settings, history: HistoryStore, user: User | None,
                        file: UploadFile, modality: str, query: str | None, limit: int) -> SearchResponse:
    check_upload(file, modality, settings.max_upload_bytes)
    search, media = media_engines(request)
    analyze, cleanup = await save_upload(file, modality, query)
    try:
        return await media_search(request, search, media, history, user, limit, query, analyze)
    finally:
        if cleanup is not None:
            cleanup()


async def upload_stream(request: Request, settings, history: HistoryStore, user: User | None,
                        file: UploadFile, modality: str, query: str | None, limit: int) -> StreamingResponse:
    check_upload(file, modality, settings.max_upload_bytes)
    search, media = media_engines(request)
    analyze, cleanup = await save_upload(file, modality, query)
    return event_stream(request, lambda progress: media_search(
        request, search, media, history, user, limit, query, analyze, progress=progress), cleanup)


@search_router.post("/audio", responses={415: {}, 422: {}, 503: {}})
async def search_audio(request: Request, settings: SettingsDependency, history: HistoryStore, user: Viewer,
                       file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> SearchResponse:
    """Голос → Whisper (тишина, музыка и выдуманные титры отсекаются) → поиск по тексту."""
    return await upload_search(request, settings, history, user, file, "audio", query, limit)


@search_router.post("/audio/stream", response_class=StreamingResponse, responses=STREAM_RESPONSES)
async def search_audio_stream(request: Request, settings: SettingsDependency, history: HistoryStore,
                              user: Viewer, file: Annotated[UploadFile, File()],
                              query: MediaQuery = None, limit: MediaLimit = 5) -> StreamingResponse:
    """То же, что /audio, событиями SSE: media (речь распознана), затем этапы поиска."""
    return await upload_stream(request, settings, history, user, file, "audio", query, limit)


@search_router.post("/video", responses={415: {}, 422: {}, 503: {}})
async def search_video(request: Request, settings: SettingsDependency, history: HistoryStore, user: Viewer,
                       file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> SearchResponse:
    """Видео → кадры 1/с (тёмные, однотонные, смазанные и повторы — вон, разные — по CLIP) →
    VLM по 4 кадрам; звук → Whisper; всё вместе → парсер и поиск."""
    return await upload_search(request, settings, history, user, file, "video", query, limit)


@search_router.post("/video/stream", response_class=StreamingResponse, responses=STREAM_RESPONSES)
async def search_video_stream(request: Request, settings: SettingsDependency, history: HistoryStore,
                              user: Viewer, file: Annotated[UploadFile, File()],
                              query: MediaQuery = None, limit: MediaLimit = 5) -> StreamingResponse:
    """То же, что /video, событиями SSE: frames, media, затем этапы поиска."""
    return await upload_stream(request, settings, history, user, file, "video", query, limit)


@search_router.post("/image", responses={415: {}, 422: {}, 503: {}})
async def search_image(request: Request, settings: SettingsDependency, history: HistoryStore, user: Viewer,
                       file: Annotated[UploadFile, File()],
                       query: MediaQuery = None, limit: MediaLimit = 5) -> SearchResponse:
    """Скриншот → описание сцены VLM → парсер и поиск."""
    return await upload_search(request, settings, history, user, file, "image", query, limit)


@search_router.post("/image/stream", response_class=StreamingResponse, responses=STREAM_RESPONSES)
async def search_image_stream(request: Request, settings: SettingsDependency, history: HistoryStore,
                              user: Viewer, file: Annotated[UploadFile, File()],
                              query: MediaQuery = None, limit: MediaLimit = 5) -> StreamingResponse:
    """То же, что /image, событиями SSE: media (сцена описана), затем этапы поиска."""
    return await upload_stream(request, settings, history, user, file, "image", query, limit)


def link_analyze(payload: LinkSearchRequest) -> Analyze:
    url = str(payload.url)
    return lambda m, progress: m.analyze_link(url, query=payload.query, progress=progress)


@search_router.post("/link", responses={422: {}, 502: {}, 503: {}})
async def search_link(payload: LinkSearchRequest, request: Request, history: HistoryStore,
                      user: Viewer) -> SearchResponse:
    """Ролик TikTok / YouTube Shorts / VK Клипы: yt-dlp скачивает (до 3 минут), дальше как видео."""
    search, media = media_engines(request)
    return await media_search(request, search, media, history, user, payload.limit, payload.query,
                              link_analyze(payload), shown_query=payload.query or str(payload.url))


@search_router.post("/link/stream", response_class=StreamingResponse, responses=STREAM_RESPONSES)
async def search_link_stream(payload: LinkSearchRequest, request: Request, history: HistoryStore,
                             user: Viewer) -> StreamingResponse:
    """То же, что /link, событиями SSE: link (скачан), frames, media, затем этапы поиска."""
    search, media = media_engines(request)
    return event_stream(request, lambda progress: media_search(
        request, search, media, history, user, payload.limit, payload.query, link_analyze(payload),
        shown_query=payload.query or str(payload.url), progress=progress))
