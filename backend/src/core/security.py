import hmac
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

import jwt
from anyio import CapacityLimiter, to_thread
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from src.core.config import AuthSettings

JWT_ALGORITHM = "HS256"
ACCESS_CLAIMS = ("sub", "exp", "iat", "jti", "type", "token_version", "iss", "aud")


def utc_now() -> datetime:
    return datetime.now(UTC)


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> bytes:
    return sha256(token.encode()).digest()


def generate_reset_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


class AuthSecurity:
    def __init__(self, settings: AuthSettings) -> None:
        self.settings = settings
        self._password_hash = PasswordHash.recommended()
        self._hash_workers = CapacityLimiter(settings.password_hash_workers)

    async def hash_password(self, password: str) -> str:
        return await to_thread.run_sync(
            self._password_hash.hash, password, limiter=self._hash_workers,
        )

    async def verify_password(self, password: str, password_hash: str) -> bool:
        try:
            return await to_thread.run_sync(
                self._password_hash.verify, password, password_hash,
                limiter=self._hash_workers,
            )
        except UnknownHashError:
            return False

    def issue_access(self, user_id: UUID, version: int, now: datetime) -> str:
        return jwt.encode(
            {
                "sub": str(user_id),
                "exp": now + timedelta(seconds=self.settings.access_ttl_s),
                "iat": now,
                "jti": str(uuid4()),
                "type": "access",
                "token_version": version,
                "iss": self.settings.jwt_issuer,
                "aud": self.settings.jwt_audience,
            },
            self.settings.jwt_secret.get_secret_value(),
            algorithm=JWT_ALGORITHM,
        )

    def read_access(self, token: str) -> tuple[UUID, int] | None:
        try:
            claims = jwt.decode(
                token, self.settings.jwt_secret.get_secret_value(),
                algorithms=[JWT_ALGORITHM],
                issuer=self.settings.jwt_issuer,
                audience=self.settings.jwt_audience,
                options={"require": list(ACCESS_CLAIMS)},
            )
            version = claims["token_version"]
            if claims["type"] != "access" or type(version) is not int or version < 0:
                return None
            return UUID(claims["sub"]), version
        except (jwt.InvalidTokenError, TypeError, ValueError):
            return None

    def reset_code_mac(self, challenge_id: UUID, code: str) -> bytes:
        secret = self.settings.reset_code_secret.get_secret_value().encode()
        return hmac.digest(secret, challenge_id.bytes + code.encode("ascii"), "sha256")
