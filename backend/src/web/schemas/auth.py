from typing import Annotated, Literal

from pydantic import EmailStr, StringConstraints, field_validator

from src.web.schemas.base import BaseSchemaModel

NewPassword = Annotated[str, StringConstraints(min_length=15, max_length=128)]


class EmailRequest(BaseSchemaModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class RegisterRequest(EmailRequest):
    password: NewPassword


class LoginRequest(EmailRequest):
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class TokenResponse(BaseSchemaModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class ForgotPasswordRequest(EmailRequest):
    pass


class VerifyResetCodeRequest(EmailRequest):
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class VerifyResetCodeResponse(BaseSchemaModel):
    reset_token: str


class ResetPasswordRequest(BaseSchemaModel):
    reset_token: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: NewPassword


class MessageResponse(BaseSchemaModel):
    message: str
