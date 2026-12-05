from datetime import date
from typing import Literal, Protocol

from ivi_ml.contracts import CatalogTable
from ivi_ml.enrichment import TitleFeatures
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, JsonValue, PositiveInt, field_validator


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


class TitleRecord(TitleFeatures):
    table: CatalogTable
    id: int

    @field_validator("actors", mode="before")
    @classmethod
    def empty_cast(cls, value):
        return () if value is None else value


class FragmentRecord(BaseModel):
    table: CatalogTable
    id: int
    kind: str = Field(min_length=1)
    part_key: str = Field(min_length=1)
    body: str = Field(min_length=1)
    source_url: HttpUrl
    scope: str | None = None
    season_number: int | None = None
    episode_number: int | None = None
    checked_at: date | None = None


class EpisodeDurationRecord(Fact):
    feature: Literal["duration_minutes"]
    scope: Literal["episode"]
    value: PositiveInt
    season_number: int = Field(ge=0)
    episode_number: int = Field(ge=0)
    tvmaze_episode_id: PositiveInt
