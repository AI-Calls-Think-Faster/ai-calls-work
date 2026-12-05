from enum import Enum


class AuthFailure(Enum):
    INVALID_CREDENTIALS = "invalid_credentials"
    INVALID_RESET = "invalid_reset"
    EMAIL_EXISTS = "email_exists"
    UNAVAILABLE = "unavailable"
    SMTP_UNAVAILABLE = "smtp_unavailable"
    RATE_LIMITED = "rate_limited"


class AuthError(Exception):
    def __init__(self, failure: AuthFailure, retry_after: int | None = None) -> None:
        super().__init__(failure.value)
        self.failure = failure
        self.retry_after = retry_after
