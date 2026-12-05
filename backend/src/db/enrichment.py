"""Streaming, validated JSONL input for enrichment imports."""
from collections.abc import Iterator
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from src.ports.enrichment import Document, Fact, RawRecord

__all__ = ["Document", "Fact", "RawRecord", "read_records"]


T = TypeVar("T", bound=BaseModel)


def read_records(path: Path, model: type[T]) -> Iterator[T]:
    with path.open(encoding="utf-8") as lines:
        for number, line in enumerate(lines, start=1):
            if line.strip():
                try:
                    yield model.model_validate_json(line)
                except ValidationError as error:
                    raise ValueError(f"{path.name}, строка {number}: неверный формат записи") from error
