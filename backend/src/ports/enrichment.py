from datetime import date
from typing import Protocol

from ivi_ml.contracts import CatalogTable
from pydantic import BaseModel, ConfigDict, HttpUrl, JsonValue

MOOD_VALENCE_FEATURE = "mood_valence"


class RawRecord(BaseModel):
    content_type: CatalogTable
    id: int
    payload: dict[str, JsonValue]
    url: HttpUrl | None = None


class Document(BaseModel):
    model_config = ConfigDict(extra="allow")
    table: CatalogTable
    id: int
    description: str
    source_url: HttpUrl
    kp_id: int | None = None


class Fact(BaseModel):
    table: CatalogTable
    id: int
    feature: str
    value: str | int | float
    evidence: str
    source_url: HttpUrl
    checked_at: date
    extracted_by: str


class RawRecordRepository(Protocol):
    def save(self, row: RawRecord, source: str) -> None: ...


class DocumentRepository(Protocol):
    def save(self, doc: Document) -> None: ...


class FactRepository(Protocol):
    def save(self, fact: Fact) -> None: ...
