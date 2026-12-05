from typing import Protocol
from uuid import UUID


class DemoProfileRepository(Protocol):
    def create_if_missing(self, user_id: UUID, email: str, *, seed_history: bool) -> None: ...
