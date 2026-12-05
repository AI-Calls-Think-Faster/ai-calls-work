from datetime import datetime
from uuid import UUID

from asyncpg import Connection

from src.web.repositories.contracts import RefreshSession


class PostgresRefreshRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    async def find(self, token_hash: bytes) -> RefreshSession | None:
        row = await self.connection.fetchrow(
            """
            SELECT id, user_id, family_id, generation, created_at, expires_at, rotated_at, revoked_at
            FROM refresh_sessions WHERE token_hash = $1
            """,
            token_hash,
        )
        return RefreshSession(**dict(row)) if row is not None else None

    async def create(
        self, user_id: UUID, family_id: UUID, generation: int,
        token_hash: bytes, now: datetime, expires_at: datetime,
    ) -> None:
        await self.connection.execute(
            """
            INSERT INTO refresh_sessions
                (user_id, family_id, generation, token_hash, created_at, expires_at)
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            user_id, family_id, generation, token_hash, now, expires_at,
        )

    async def rotate(self, session_id: UUID, now: datetime) -> None:
        await self.connection.execute(
            "UPDATE refresh_sessions SET rotated_at = $2 WHERE id = $1", session_id, now,
        )

    async def revoke_family(self, user_id: UUID, family_id: UUID, now: datetime) -> None:
        await self.connection.execute(
            """
            UPDATE refresh_sessions SET revoked_at = $3
            WHERE user_id = $1 AND family_id = $2 AND revoked_at IS NULL
            """,
            user_id, family_id, now,
        )

    async def revoke_all(self, user_id: UUID, now: datetime) -> None:
        await self.connection.execute(
            "UPDATE refresh_sessions SET revoked_at = $2 WHERE user_id = $1 AND revoked_at IS NULL",
            user_id, now,
        )
