import logging
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

SEARCH_PREFIX = "/api/v1/search/"
UPLOAD_PATHS = {SEARCH_PREFIX + name for name in ("audio", "video", "image")}
# The file limit is checked separately after multipart parsing.
MULTIPART_OVERHEAD = 64 * 1024


class SearchRequestMiddleware:
    def __init__(self, app: ASGIApp, max_upload_bytes: int):
        self.app = app
        self.body_limit = max_upload_bytes + MULTIPART_OVERHEAD

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(SEARCH_PREFIX):
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        state["request_id"] = str(uuid4())
        state["search_started"] = perf_counter()
        received = 0
        over_limit = False

        async def limited_receive() -> Message:
            nonlocal received, over_limit
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.body_limit:
                over_limit = True
                # Starlette's multipart parser closes its open temporary files on this exception.
                raise MultiPartException("Превышен лимит загрузки")
            return message

        def response_headers(status: int) -> dict[str, str]:
            elapsed_ms = round((perf_counter() - state["search_started"]) * 1000)
            logger.info("search path=%s status=%d elapsed_ms=%d request_id=%s",
                        scope["path"], status, elapsed_ms, state["request_id"])
            return {"X-Request-ID": state["request_id"], "Server-Timing": f"search;dur={elapsed_ms}"}

        async def send_with_id(message: Message) -> None:
            if over_limit:
                if message["type"] == "http.response.start":
                    response = JSONResponse({"detail": "Превышен лимит загрузки"}, status_code=413,
                                            headers=response_headers(413))
                    await response(scope, receive, send)
                return
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(response_headers(message["status"]))
            await send(message)

        await self.app(scope, limited_receive if scope["path"] in UPLOAD_PATHS else receive, send_with_id)
