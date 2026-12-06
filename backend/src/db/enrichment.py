"""Streaming, validated JSONL input for enrichment imports."""
import hashlib
import json
import re
from collections.abc import Iterable, Iterator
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


def verify_manifest(manifest: Path, inputs: Iterable[Path]) -> None:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    hashes = data.get("jsonl_sha256", data.get("sha256"))
    if not isinstance(hashes, dict):
        raise ValueError(f"{manifest.name}: нет словаря SHA-256 по именам файлов")
    _verify_hashes(hashes, inputs)


def verify_sha256sums(manifest: Path, inputs: Iterable[Path]) -> None:
    hashes = {}
    for number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        entry = re.fullmatch(r"([0-9a-fA-F]{64})[ \t]+[*]?(?:\./)?(.+)", line)
        if entry is None:
            raise ValueError(f"{manifest.name}, строка {number}: неверная запись SHA-256")
        digest, name = entry.groups()
        if name in hashes:
            raise ValueError(f"{manifest.name}: повтор имени {name}")
        hashes[name] = digest.lower()
    _verify_hashes(hashes, inputs)


def _verify_hashes(hashes: dict, inputs: Iterable[Path]) -> None:
    for path in inputs:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != hashes.get(path.name):
            raise ValueError(f"{path.name}: SHA-256 отсутствует или не совпадает с манифестом")
