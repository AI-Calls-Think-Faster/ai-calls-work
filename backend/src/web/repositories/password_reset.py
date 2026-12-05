from datetime import datetime
from uuid import UUID

from asyncpg import Connection

from src.web.repositories.contracts import ResetChallenge, ResetGrant

GRANT_SELECT = """
    SELECT g.challenge_id, c.user_id, g.expires_at, g.consumed_at, g.invalidated_at
    FROM password_reset_grants AS g
    JOIN password_reset_challenges AS c ON c.id = g.challenge_id
"""


class PostgresPasswordResetRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    async def latest_challenge(self, user_id: UUID) -> ResetChallenge | None:
        row = await self.connection.fetchrow(
            """
            SELECT id, user_id, code_mac, attempts_used, max_attempts, created_at,
                   expires_at, verified_at, invalidated_at
            FROM password_reset_challenges WHERE user_id = $1
            ORDER BY created_at DESC, id DESC LIMIT 1
            """,
            user_id,
        )
        return ResetChallenge(**dict(row)) if row is not None else None

    async def create_challenge(
        self, challenge_id: UUID, user_id: UUID, code_mac: bytes, max_attempts: int,
        now: datetime, expires_at: datetime,
    ) -> None:
        await self.connection.execute(
            """
            INSERT INTO password_reset_challenges
                (id, user_id, code_mac, max_attempts, created_at, expires_at)
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            challenge_id, user_id, code_mac, max_attempts, now, expires_at,
        )

    async def invalidate_challenges(self, user_id: UUID, now: datetime) -> None:
        await self.connection.execute(
            """
            UPDATE password_reset_challenges SET invalidated_at = $2
            WHERE user_id = $1 AND verified_at IS NULL AND invalidated_at IS NULL
            """,
            user_id, now,
        )

    async def fail_attempt(self, challenge_id: UUID) -> None:
        await self.connection.execute(
            "UPDATE password_reset_challenges SET attempts_used = attempts_used + 1 WHERE id = $1",
            challenge_id,
        )

    async def verify_challenge(self, challenge_id: UUID, now: datetime) -> None:
        await self.connection.execute(
            "UPDATE password_reset_challenges SET verified_at = $2 WHERE id = $1",
            challenge_id, now,
        )

    async def create_grant(
        self, challenge_id: UUID, token_hash: bytes, now: datetime, expires_at: datetime,
    ) -> None:
        await self.connection.execute(
            """
            INSERT INTO password_reset_grants (challenge_id, token_hash, created_at, expires_at)
            VALUES ($1, $2, $3, $4)
            """,
            challenge_id, token_hash, now, expires_at,
        )

    async def find_grant(self, token_hash: bytes) -> ResetGrant | None:
        row = await self.connection.fetchrow(GRANT_SELECT + " WHERE g.token_hash = $1", token_hash)
        return ResetGrant(**dict(row)) if row is not None else None

    async def lock_grant(self, challenge_id: UUID) -> ResetGrant | None:
        row = await self.connection.fetchrow(
            GRANT_SELECT + " WHERE g.challenge_id = $1 FOR UPDATE OF g", challenge_id,
        )
        return ResetGrant(**dict(row)) if row is not None else None

    async def consume_grant(self, challenge_id: UUID, now: datetime) -> None:
        await self.connection.execute(
            "UPDATE password_reset_grants SET consumed_at = $2 WHERE challenge_id = $1",
            challenge_id, now,
        )

    async def invalidate_grants(self, user_id: UUID, now: datetime) -> None:
        await self.connection.execute(
            """
            UPDATE password_reset_grants AS g SET invalidated_at = $2
            FROM password_reset_challenges AS c
            WHERE c.id = g.challenge_id AND c.user_id = $1
              AND g.consumed_at IS NULL AND g.invalidated_at IS NULL
            """,
            user_id, now,
        )
