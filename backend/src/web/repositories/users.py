from uuid import UUID

from asyncpg import Connection

from src.web.repositories.contracts import User

USER_COLUMNS = "id, email, password_hash, is_active, token_version, created_at"


class PostgresUsersRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    async def create(self, email: str, password_hash: str) -> User | None:
        row = await self.connection.fetchrow(
            f"""
            INSERT INTO users (email, password_hash) VALUES ($1, $2)
            ON CONFLICT (email) DO NOTHING
            RETURNING {USER_COLUMNS}
            """,
            email, password_hash,
        )
        return User(**dict(row)) if row is not None else None

    async def by_email(self, email: str) -> User | None:
        row = await self.connection.fetchrow(
            f"SELECT {USER_COLUMNS} FROM users WHERE email = $1", email,
        )
        return User(**dict(row)) if row is not None else None

    async def by_id(self, user_id: UUID, *, lock: bool = False) -> User | None:
        sql = f"SELECT {USER_COLUMNS} FROM users WHERE id = $1"
        if lock:
            sql += " FOR UPDATE"
        row = await self.connection.fetchrow(sql, user_id)
        return User(**dict(row)) if row is not None else None

    async def replace_password(self, user_id: UUID, password_hash: str) -> None:
        await self.connection.execute(
            "UPDATE users SET password_hash = $2, token_version = token_version + 1 WHERE id = $1",
            user_id, password_hash,
        )
