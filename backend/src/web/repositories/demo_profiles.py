from typing import Protocol
from uuid import UUID

from psycopg import Connection


class DemoProfileRepository(Protocol):
    def create_if_missing(self, user_id: UUID, email: str, *, seed_history: bool) -> None: ...


class PostgresDemoProfileRepository:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def create_if_missing(self, user_id: UUID, email: str, *, seed_history: bool) -> None:
        inserted = self.connection.execute("""
            INSERT INTO users (id, email, password_hash) VALUES (%s, %s, 'disabled')
            ON CONFLICT (id) DO NOTHING RETURNING id
        """, (user_id, email)).fetchone()
        if inserted and seed_history:
            self.connection.execute("""
                INSERT INTO watch_history (profile_id, catalog_table, catalog_id)
                SELECT %s, content_type, id FROM catalog_item WHERE content_type = 'movie'
                AND ((title = 'Брат' AND 1997 = ANY(years)) OR (title = '1+1' AND 2011 = ANY(years)))
            """, (user_id,))
