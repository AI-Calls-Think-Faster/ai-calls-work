from math import ceil

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from src.core.config import AuthSettings
from src.core.security import utc_now
from src.web.auth_http import AUTH_PREFIX
from src.web.dependencies import (
    Runtime, SettingsDependency, client_ip, require_csrf,
)
from src.web.schemas.auth import (
    ForgotPasswordRequest, LoginRequest, MessageResponse, RegisterRequest,
    ResetPasswordRequest, TokenResponse, VerifyResetCodeRequest, VerifyResetCodeResponse,
)
from src.web.schemas.users import UserResponse
from src.web.services.auth import SessionTokens

auth_router = APIRouter(prefix=AUTH_PREFIX, tags=["Auth"])
FORGOT_MESSAGE = "Если аккаунт существует, инструкция по восстановлению будет отправлена"


def _token_response(
    response: Response, tokens: SessionTokens, settings: AuthSettings,
) -> TokenResponse:
    remaining = ceil((tokens.refresh_expires_at - utc_now()).total_seconds())
    response.set_cookie(
        settings.cookie_name,
        tokens.refresh_token,
        max_age=max(0, remaining),
        expires=tokens.refresh_expires_at,
        path=AUTH_PREFIX,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=tokens.access_token, expires_in=settings.access_ttl_s)


@auth_router.post("/register", status_code=201)
async def register(payload: RegisterRequest, runtime: Runtime) -> UserResponse:
    user = await runtime.auth.register(payload.email, payload.password)
    return UserResponse.model_validate(user)


@auth_router.post("/login", dependencies=[Depends(require_csrf)])
async def login(
    payload: LoginRequest, request: Request, response: Response,
    runtime: Runtime, settings: SettingsDependency,
) -> TokenResponse:
    runtime.limits.check("login", client_ip(request), payload.email)
    tokens = await runtime.auth.login(payload.email, payload.password)
    return _token_response(response, tokens, settings.auth)


@auth_router.post("/refresh", dependencies=[Depends(require_csrf)])
async def refresh(
    request: Request, response: Response, runtime: Runtime, settings: SettingsDependency,
) -> TokenResponse:
    tokens = await runtime.auth.refresh(request.cookies.get(settings.auth.cookie_name))
    return _token_response(response, tokens, settings.auth)


@auth_router.post("/logout", status_code=204, dependencies=[Depends(require_csrf)])
async def logout(
    request: Request, response: Response, runtime: Runtime, settings: SettingsDependency,
) -> None:
    await runtime.auth.logout(request.cookies.get(settings.auth.cookie_name))
    response.delete_cookie(
        settings.auth.cookie_name, path=AUTH_PREFIX,
        secure=settings.auth.cookie_secure, httponly=True, samesite="lax",
    )


@auth_router.post("/forgot", status_code=202)
async def forgot_password(
    payload: ForgotPasswordRequest, request: Request, runtime: Runtime,
    background_tasks: BackgroundTasks,
) -> MessageResponse:
    runtime.password_reset.require_delivery()
    runtime.limits.check("forgot", client_ip(request), payload.email)
    message = await runtime.password_reset.request_code(payload.email)
    if message is not None:
        background_tasks.add_task(runtime.password_reset.deliver_code, message)
    return MessageResponse(message=FORGOT_MESSAGE)


@auth_router.post("/reset-code/verify")
async def verify_reset_code(
    payload: VerifyResetCodeRequest, request: Request, response: Response, runtime: Runtime,
) -> VerifyResetCodeResponse:
    runtime.limits.check("verify", client_ip(request), payload.email)
    token = await runtime.password_reset.verify_code(payload.email, payload.code)
    response.headers["Cache-Control"] = "no-store"
    return VerifyResetCodeResponse(reset_token=token)


@auth_router.post("/reset-password", status_code=204)
async def reset_password(payload: ResetPasswordRequest, runtime: Runtime) -> None:
    await runtime.password_reset.reset_password(payload.reset_token, payload.new_password)
