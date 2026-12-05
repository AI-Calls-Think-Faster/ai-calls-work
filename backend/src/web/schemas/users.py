from datetime import datetime
from uuid import UUID

from pydantic import EmailStr

from src.web.schemas.base import BaseSchemaModel


class UserResponse(BaseSchemaModel):
    id: UUID
    email: EmailStr
    is_active: bool
    created_at: datetime
