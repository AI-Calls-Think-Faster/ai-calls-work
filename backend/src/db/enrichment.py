"""Adapters for raw Ivi snapshots and the team's documents.jsonl / facts.jsonl export."""
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import TypeVar

from ivi_ml.contracts import CatalogTable
from pydantic import BaseModel, ConfigDict, HttpUrl, JsonValue, ValidationError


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


T = TypeVar("T", bound=BaseModel)


def read_records(path: Path, model: type[T]) -> Iterator[T]:
    with path.open(encoding="utf-8") as lines:
        for number, line in enumerate(lines, start=1):
            if line.strip():
                try:
                    yield model.model_validate_json(line)
                except ValidationError as error:
                    raise ValueError(f"{path.name}, строка {number}: неверный формат записи") from error
