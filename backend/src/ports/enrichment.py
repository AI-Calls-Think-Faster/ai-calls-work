from datetime import date
from typing import Protocol

from ivi_ml.contracts import CatalogTable
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, JsonValue, field_validator

EXTERNAL_ID_DOMAINS = {"imdb.com": "imdb", "themoviedb.org": "tmdb", "tvmaze.com": "tvmaze"}
EXTERNAL_ID_PROVIDERS = frozenset((*EXTERNAL_ID_DOMAINS.values(), "tmdb_movie", "tmdb_tv"))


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


class FragmentRecord(BaseModel):
    table: CatalogTable
    id: int
    kind: str = Field(min_length=1)
    part_key: str = Field(min_length=1)
    body: str = Field(min_length=1)
    source_url: HttpUrl

    @field_validator("kind")
    @classmethod
    def source_fragment_kind(cls, kind: str) -> str:
        if kind in {"chunk", "catalog"}:
            raise ValueError("Этот kind зарезервирован для кэша векторов")
        return kind


class Fact(BaseModel):
    table: CatalogTable
    id: int
    feature: str
    value: str | int | float
    evidence: str
    source_url: HttpUrl
    checked_at: date
    extracted_by: str
    actor: str | None = None
    source: str | None = None

    def external_identifier(self) -> tuple[str, str] | None:
        if self.feature != "external_id":
            return None
        value = str(self.value).strip()
        prefix, separator, identifier = value.partition(":")
        if separator:
            if self.source and self.source.lower() != prefix.lower():
                raise ValueError(f"Несовместимые источники external_id для {self.table}:{self.id}")
            provider, value = prefix.lower(), identifier.strip()
        else:
            host = (self.source_url.host or "").lower()
            provider = (self.source or "").lower() or next(
                (name for domain, name in EXTERNAL_ID_DOMAINS.items() if host == domain or host.endswith("." + domain)),
                "",
            )
        if provider not in EXTERNAL_ID_PROVIDERS or not value:
            raise ValueError(f"Для external_id {self.table}:{self.id} нужны известный источник и непустой идентификатор")
        return provider, value


class RawRecordRepository(Protocol):
    def save(self, row: RawRecord, source: str) -> None: ...


class DocumentRepository(Protocol):
    def save(self, doc: Document) -> None: ...

    def save_fragment(self, fragment: FragmentRecord) -> None: ...


class FactRepository(Protocol):
    def save(self, fact: Fact) -> None: ...
