from typing import Literal

from fastapi import APIRouter, HTTPException, Response

from src.services.demo_profiles import DEMO_PROFILES
from src.web.auth_http import API_PREFIX
from src.web.dependencies import Runtime, SettingsDependency
from src.web.schemas.auth import TokenResponse

demo_router = APIRouter(prefix=API_PREFIX + "/demo/profiles", tags=["Demo"])


@demo_router.post("/{slug}/token")
async def demo_token(slug: Literal["profile-a", "profile-b"], response: Response,
                     runtime: Runtime, settings: SettingsDependency) -> TokenResponse:
    if not settings.demo_profiles_enabled:
        raise HTTPException(404, "Демопрофили выключены")
    profile = DEMO_PROFILES[slug]
    token = await runtime.auth.demo_access(profile)
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=token, expires_in=settings.auth.access_ttl_s)
