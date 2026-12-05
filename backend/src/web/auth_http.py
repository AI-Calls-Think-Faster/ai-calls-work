from fastapi import Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.web.auth_errors import AuthError, AuthFailure
from src.web.repositories.contracts import StorageUnavailable

API_PREFIX = "/api/v1"
AUTH_PREFIX = API_PREFIX + "/auth"

ERRORS = {
    AuthFailure.INVALID_CREDENTIALS: (401, "Недействительные учётные данные"),
    AuthFailure.INVALID_RESET: (400, "Код или разрешение на восстановление недействительны"),
    AuthFailure.EMAIL_EXISTS: (409, "Аккаунт с таким email уже существует"),
    AuthFailure.UNAVAILABLE: (503, "Авторизация временно недоступна"),
    AuthFailure.SMTP_UNAVAILABLE: (503, "Отправка писем восстановления не настроена"),
    AuthFailure.RATE_LIMITED: (429, "Слишком много запросов. Попробуйте позже"),
}


async def auth_error_handler(request: Request, exc: AuthError) -> JSONResponse:
    status, message = ERRORS[exc.failure]
    headers = {"Cache-Control": "no-store"}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if exc.retry_after is not None:
        headers["Retry-After"] = str(exc.retry_after)
    return JSONResponse({"detail": message}, status_code=status, headers=headers)


async def storage_error_handler(request: Request, exc: StorageUnavailable) -> JSONResponse:
    if request.url.path.startswith((API_PREFIX + "/me/watch-history", API_PREFIX + "/catalog/")):
        return JSONResponse({"detail": "Хранилище временно недоступно"}, status_code=503)
    return await auth_error_handler(request, AuthError(AuthFailure.UNAVAILABLE))


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    if request.url.path.startswith(AUTH_PREFIX + "/"):
        details = [
            {"type": error["type"], "loc": error["loc"], "msg": error["msg"]}
            for error in exc.errors()
        ]
        return JSONResponse({"detail": details}, status_code=422)
    return await request_validation_exception_handler(request, exc)
