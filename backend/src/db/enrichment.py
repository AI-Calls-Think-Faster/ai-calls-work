"""Adapters for raw Ivi snapshots and the team's documents.jsonl / facts.jsonl export."""
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import TypeVar
from uuid import NAMESPACE_URL, uuid5

from ivi_ml.contracts import CatalogTable
from psycopg import Connection
from psycopg.types.json import Jsonb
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


def store_raw(conn: Connection, row: RawRecord, source: str) -> None:
    conn.execute("""
        INSERT INTO content_raw (catalog_table, catalog_id, source, payload, source_url)
        VALUES (%s, %s, %s, %s, %s) ON CONFLICT (catalog_table, catalog_id, source) DO UPDATE
        SET payload = excluded.payload, source_url = excluded.source_url, updated_at = now()
        WHERE (content_raw.payload, content_raw.source_url) IS DISTINCT FROM (excluded.payload, excluded.source_url)
    """, (row.content_type, row.id, source, Jsonb(row.payload), str(row.url) if row.url else None))


def store_document(conn: Connection, doc: Document) -> None:
    store_raw(conn, RawRecord(content_type=doc.table, id=doc.id, url=doc.source_url,
                              payload=doc.model_dump(mode="json")), "elisey")
    conn.execute("""
        INSERT INTO content_fragments (catalog_table, catalog_id, kind, part_key, body, source_url)
        VALUES (%s, %s, 'description', 'elisey', %s, %s)
        ON CONFLICT (catalog_table, catalog_id, kind, part_key) DO UPDATE
        SET body = excluded.body, source_url = excluded.source_url
    """, (doc.table, doc.id, doc.description, str(doc.source_url)))
    if doc.kp_id is not None:
        conn.execute("""
            INSERT INTO content_external_ids (catalog_table, catalog_id, source, external_id, url)
            VALUES (%s, %s, 'kinopoisk', %s, %s) ON CONFLICT DO NOTHING
        """, (doc.table, doc.id, str(doc.kp_id), f"https://www.kinopoisk.ru/film/{doc.kp_id}/"))


def store_fact(conn: Connection, fact: Fact) -> None:
    key = f"{fact.table}:{fact.id}:{fact.source_url}:{fact.feature}:{fact.value}"
    conn.execute("""
        INSERT INTO content_evidence (id, catalog_table, catalog_id, feature, fact, quote, url, checked_at, extracted_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET quote = excluded.quote, checked_at = excluded.checked_at,
                                      extracted_by = excluded.extracted_by
    """, (uuid5(NAMESPACE_URL, key), fact.table, fact.id, fact.feature, str(fact.value),
          fact.evidence, str(fact.source_url), fact.checked_at, fact.extracted_by))
    if fact.feature in {"actor", "director"}:
        conn.execute("""
            INSERT INTO content_persons (catalog_table, catalog_id, name, role)
            VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
        """, (fact.table, fact.id, str(fact.value), fact.feature))
