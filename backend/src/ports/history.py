from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.ports.catalog import CatalogRow

HistoryPosition = tuple[datetime, str, int]


class HistoryRepository(Protocol):
    def history(self, profile: UUID, limit: int, after: HistoryPosition | None) -> list[tuple[CatalogRow, datetime]]: ...
    def keys(self, profile: UUID) -> set[tuple[str, int]]: ...
    def mark(self, profile: UUID, table: str, item_id: int) -> bool: ...
    def remove(self, profile: UUID, table: str, item_id: int) -> None: ...
