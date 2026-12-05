from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import uuid4

from src.core.config import AuthSettings
from src.core.security import AuthSecurity, generate_token, token_digest, utc_now
from src.services.demo_profiles import DemoProfile
from src.web.auth_errors import AuthError, AuthFailure
from src.web.repositories.contracts import AuthStore, User


@dataclass(frozen=True)
class SessionTokens:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    refresh_expires_at: datetime


class AuthService:
    def __init__(
        self, store: AuthStore, settings: AuthSettings, security: AuthSecurity,
        dummy_password_hash: str,
    ) -> None:
        self.store = store
        self.settings = settings
        self.security = security
        self._dummy_password_hash = dummy_password_hash

    async def register(self, email: str, password: str) -> User:
        password_hash = await self.security.hash_password(password)
        async with self.store.transaction() as repos:
            user = await repos.users.create(email, password_hash)
        if user is None:
            raise AuthError(AuthFailure.EMAIL_EXISTS)
        return user

    def _require_jwt(self) -> None:
        if not self.settings.jwt_secret.get_secret_value():
            raise AuthError(AuthFailure.UNAVAILABLE)

    async def demo_access(self, profile: DemoProfile) -> str:
        self._require_jwt()
        async with self.store.transaction() as repos:
            user = await repos.users.by_id(profile.user_id)
        if user is None or user.email != profile.email or not user.is_active:
            raise AuthError(AuthFailure.UNAVAILABLE)
        return self.security.issue_access(user.id, user.token_version, utc_now())

    async def login(self, email: str, password: str) -> SessionTokens:
        self._require_jwt()
        async with self.store.transaction() as repos:
            user = await repos.users.by_email(email)
        password_hash = user.password_hash if user else self._dummy_password_hash
        valid = await self.security.verify_password(password, password_hash)
        if not valid or user is None or not user.is_active:
            raise AuthError(AuthFailure.INVALID_CREDENTIALS)

        async with self.store.transaction() as repos:
            current_user = await repos.users.by_id(user.id, lock=True)
            if (
                current_user is None or not current_user.is_active
                or current_user.password_hash != password_hash
            ):
                raise AuthError(AuthFailure.INVALID_CREDENTIALS)
            now = utc_now()
            expires_at = now + timedelta(seconds=self.settings.refresh_ttl_s)
            refresh_token = generate_token()
            await repos.refresh.create(
                user.id, uuid4(), 0, token_digest(refresh_token), now, expires_at,
            )
            return self._tokens(current_user, refresh_token, expires_at, now)

    async def refresh(self, token: str | None) -> SessionTokens:
        if not token:
            raise AuthError(AuthFailure.INVALID_CREDENTIALS)
        self._require_jwt()
        tokens = await self._rotate(token_digest(token))
        if tokens is None:
            raise AuthError(AuthFailure.INVALID_CREDENTIALS)
        return tokens

    async def _rotate(self, digest: bytes) -> SessionTokens | None:
        async with self.store.transaction() as repos:
            candidate = await repos.refresh.find(digest)
            if candidate is None:
                return None

            # Re-read after locking the user, including changes committed by other requests.
            user = await repos.users.by_id(candidate.user_id, lock=True)
            session = await repos.refresh.find(digest) if user is not None else None
            now = utc_now()
            if session is None or session.expires_at <= now or session.revoked_at is not None:
                return None
            if session.rotated_at is not None:
                await repos.refresh.revoke_family(session.user_id, session.family_id, now)
                # A normal return commits the revocation before the service raises 401.
                return None
            if user is None or not user.is_active:
                return None

            refresh_token = generate_token()
            await repos.refresh.rotate(session.id, now)
            await repos.refresh.create(
                user.id, session.family_id, session.generation + 1,
                token_digest(refresh_token), now, session.expires_at,
            )
            return self._tokens(user, refresh_token, session.expires_at, now)

    async def logout(self, token: str | None) -> None:
        if not token:
            return
        async with self.store.transaction() as repos:
            session = await repos.refresh.find(token_digest(token))
            if session is not None and await repos.users.by_id(session.user_id, lock=True):
                await repos.refresh.revoke_family(session.user_id, session.family_id, utc_now())

    async def current_user(self, token: str) -> User:
        self._require_jwt()
        claims = self.security.read_access(token)
        if claims is None:
            raise AuthError(AuthFailure.INVALID_CREDENTIALS)
        user_id, token_version = claims
        async with self.store.transaction() as repos:
            user = await repos.users.by_id(user_id)
        if user is None or not user.is_active or user.token_version != token_version:
            raise AuthError(AuthFailure.INVALID_CREDENTIALS)
        return user

    def _tokens(
        self, user: User, refresh_token: str, expires_at: datetime, now: datetime,
    ) -> SessionTokens:
        access_token = self.security.issue_access(user.id, user.token_version, now)
        return SessionTokens(access_token, refresh_token, expires_at)
