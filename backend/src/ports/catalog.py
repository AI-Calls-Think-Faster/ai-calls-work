from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class CatalogRow:
    content_type: str  # movie | compilation
    id: int
    title: str
    synopsis: str
    years: list[int]
    genres: list[str]
    categories: list[str]
    age_restriction: int | None
    origin_country: list[str]
    ivi_rating: float | None
    poster: str | None


@dataclass(frozen=True)
class CatalogImport:
    source_name: str
    source_sha256: str
    movies: int
    compilations: int
    imported_at: datetime


TitlePosition = tuple[str, str, int]


class CatalogImportRepository(Protocol):
    def lock_import(self) -> None: ...
    def latest_import(self) -> CatalogImport | None: ...
    def replace(self, rows: Iterable[CatalogRow], *, source_name: str, source_sha256: str) -> CatalogImport: ...


class CatalogRepository(CatalogImportRepository, Protocol):
    def fetch_all(self) -> list[CatalogRow]: ...
    def titles(self, query: str, limit: int, after: TitlePosition | None) -> list[CatalogRow]: ...
