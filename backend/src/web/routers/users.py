from typing import Annotated

from fastapi import APIRouter, Depends

from src.web.auth_http import API_PREFIX
from src.web.dependencies import get_current_user
from src.web.repositories.contracts import User
from src.web.schemas.users import UserResponse

users_router = APIRouter(prefix=API_PREFIX + "/users", tags=["Users"])


@users_router.get("/me")
async def me(user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    return UserResponse.model_validate(user)
