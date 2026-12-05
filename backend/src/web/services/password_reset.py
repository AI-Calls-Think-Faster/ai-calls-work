import hmac
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from time import monotonic
from typing import TypeGuard
from uuid import uuid4

from anyio import sleep

from src.core.config import AuthSettings
from src.core.security import (
    AuthSecurity, generate_reset_code, generate_token, token_digest, utc_now,
)
from src.web.auth_errors import AuthError, AuthFailure
from src.web.clients.smtp import ResetMailer, SMTPDeliveryError
from src.web.repositories.contracts import AuthStore, ResetGrant

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResetMessage:
    recipient: str = field(repr=False)
    code: str = field(repr=False)


class PasswordResetService:
    def __init__(
        self, store: AuthStore, settings: AuthSettings, security: AuthSecurity,
        mailer: ResetMailer,
    ) -> None:
        self.store = store
        self.settings = settings
        self.security = security
        self.mailer = mailer

    def require_delivery(self) -> None:
        if not self.mailer.configured:
            raise AuthError(AuthFailure.SMTP_UNAVAILABLE)
        self._require_reset_secret()

    def _require_reset_secret(self) -> None:
        if not self.settings.reset_code_secret.get_secret_value():
            raise AuthError(AuthFailure.UNAVAILABLE)

    async def request_code(self, email: str) -> ResetMessage | None:
        self.require_delivery()
        started = monotonic()
        try:
            return await self._create_challenge(email)
        finally:
            remaining = self.settings.forgot_min_latency_s - (monotonic() - started)
            if remaining > 0:
                await sleep(remaining)

    async def _create_challenge(self, email: str) -> ResetMessage | None:
        async with self.store.transaction() as repos:
            candidate = await repos.users.by_email(email)
            user = await repos.users.by_id(candidate.id, lock=True) if candidate else None
            if user is None or not user.is_active:
                return None

            now = utc_now()
            previous = await repos.reset.latest_challenge(user.id)
            cooldown = timedelta(seconds=self.settings.reset_resend_interval_s)
            if previous and previous.created_at + cooldown > now:
                return None

            await repos.reset.invalidate_challenges(user.id, now)
            challenge_id, code = uuid4(), generate_reset_code()
            await repos.reset.create_challenge(
                challenge_id, user.id, self.security.reset_code_mac(challenge_id, code),
                self.settings.reset_max_attempts, now,
                now + timedelta(seconds=self.settings.reset_code_ttl_s),
            )
            return ResetMessage(user.email, code)

    async def deliver_code(self, message: ResetMessage) -> None:
        try:
            await self.mailer.send_code(
                message.recipient, message.code, self.settings.reset_code_ttl_s,
            )
        except SMTPDeliveryError:
            logger.warning("Password reset email delivery failed")

    async def verify_code(self, email: str, code: str) -> str:
        self._require_reset_secret()
        token = await self._verify_code(email, code)
        if token is None:
            raise AuthError(AuthFailure.INVALID_RESET)
        return token

    async def _verify_code(self, email: str, code: str) -> str | None:
        async with self.store.transaction() as repos:
            candidate = await repos.users.by_email(email)
            user = await repos.users.by_id(candidate.id, lock=True) if candidate else None
            if user is None or not user.is_active:
                return None
            challenge = await repos.reset.latest_challenge(user.id)
            now = utc_now()
            if (
                challenge is None or challenge.expires_at <= now
                or challenge.verified_at is not None or challenge.invalidated_at is not None
                or challenge.attempts_used >= challenge.max_attempts
            ):
                return None

            code_mac = self.security.reset_code_mac(challenge.id, code)
            if not hmac.compare_digest(code_mac, challenge.code_mac):
                await repos.reset.fail_attempt(challenge.id)
                return None

            token = generate_token()
            await repos.reset.verify_challenge(challenge.id, now)
            await repos.reset.create_grant(
                challenge.id, token_digest(token), now,
                now + timedelta(seconds=self.settings.reset_grant_ttl_s),
            )
            return token

    async def reset_password(self, token: str, new_password: str) -> None:
        async with self.store.transaction() as repos:
            candidate = await repos.reset.find_grant(token_digest(token))
        if not _is_valid_grant(candidate, utc_now()):
            raise AuthError(AuthFailure.INVALID_RESET)

        password_hash = await self.security.hash_password(new_password)
        async with self.store.transaction() as repos:
            user = await repos.users.by_id(candidate.user_id, lock=True)
            if user is None or not user.is_active:
                raise AuthError(AuthFailure.INVALID_RESET)
            grant = await repos.reset.lock_grant(candidate.challenge_id)
            now = utc_now()
            if not _is_valid_grant(grant, now):
                raise AuthError(AuthFailure.INVALID_RESET)

            await repos.users.replace_password(user.id, password_hash)
            await repos.refresh.revoke_all(user.id, now)
            await repos.reset.consume_grant(candidate.challenge_id, now)
            await repos.reset.invalidate_challenges(user.id, now)
            await repos.reset.invalidate_grants(user.id, now)


def _is_valid_grant(grant: ResetGrant | None, now: datetime) -> TypeGuard[ResetGrant]:
    return (
        grant is not None and grant.expires_at > now
        and grant.consumed_at is None and grant.invalidated_at is None
    )
