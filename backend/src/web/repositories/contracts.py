from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class User:
    id: UUID
    email: str
    password_hash: str = field(repr=False)
    is_active: bool
    token_version: int
    created_at: datetime


@dataclass(frozen=True)
class RefreshSession:
    id: UUID
    user_id: UUID
    family_id: UUID
    generation: int
    created_at: datetime
    expires_at: datetime
    rotated_at: datetime | None
    revoked_at: datetime | None


@dataclass(frozen=True)
class ResetChallenge:
    id: UUID
    user_id: UUID
    code_mac: bytes = field(repr=False)
    attempts_used: int
    max_attempts: int
    created_at: datetime
    expires_at: datetime
    verified_at: datetime | None
    invalidated_at: datetime | None


@dataclass(frozen=True)
class ResetGrant:
    challenge_id: UUID
    user_id: UUID
    expires_at: datetime
    consumed_at: datetime | None
    invalidated_at: datetime | None


class UsersRepository(Protocol):
    async def create(self, email: str, password_hash: str) -> User | None: ...
    async def by_email(self, email: str) -> User | None: ...
    async def by_id(self, user_id: UUID, *, lock: bool = False) -> User | None: ...
    async def replace_password(self, user_id: UUID, password_hash: str) -> None: ...


class RefreshRepository(Protocol):
    async def find(self, token_hash: bytes) -> RefreshSession | None: ...
    async def create(
        self, user_id: UUID, family_id: UUID, generation: int,
        token_hash: bytes, now: datetime, expires_at: datetime,
    ) -> None: ...
    async def rotate(self, session_id: UUID, now: datetime) -> None: ...
    async def revoke_family(self, user_id: UUID, family_id: UUID, now: datetime) -> None: ...
    async def revoke_all(self, user_id: UUID, now: datetime) -> None: ...


class PasswordResetRepository(Protocol):
    async def latest_challenge(self, user_id: UUID) -> ResetChallenge | None: ...
    async def create_challenge(
        self, challenge_id: UUID, user_id: UUID, code_mac: bytes, max_attempts: int,
        now: datetime, expires_at: datetime,
    ) -> None: ...
    async def invalidate_challenges(self, user_id: UUID, now: datetime) -> None: ...
    async def fail_attempt(self, challenge_id: UUID) -> None: ...
    async def verify_challenge(self, challenge_id: UUID, now: datetime) -> None: ...
    async def create_grant(
        self, challenge_id: UUID, token_hash: bytes, now: datetime, expires_at: datetime,
    ) -> None: ...
    async def find_grant(self, token_hash: bytes) -> ResetGrant | None: ...
    async def lock_grant(self, challenge_id: UUID) -> ResetGrant | None: ...
    async def consume_grant(self, challenge_id: UUID, now: datetime) -> None: ...
    async def invalidate_grants(self, user_id: UUID, now: datetime) -> None: ...


@dataclass(frozen=True)
class AuthRepositories:
    users: UsersRepository
    refresh: RefreshRepository
    reset: PasswordResetRepository


class AuthStore(Protocol):
    def transaction(self) -> AbstractAsyncContextManager[AuthRepositories]: ...


class StorageUnavailable(Exception):
    """The auth database could not complete the request."""
