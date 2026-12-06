"""Small repository adapters for exercising application services without PostgreSQL."""
from collections.abc import Iterator
from dataclasses import dataclass, field

import numpy as np

from src.ports.embeddings import CardEmbedding, EmbeddingKind
from src.ports.enrichment import Document, Fact, FragmentRecord, RawRecord


@dataclass
class MemoryRawRecords:
    rows: dict[tuple[str, int, str], RawRecord] = field(default_factory=dict)

    def save(self, row: RawRecord, source: str) -> None:
        self.rows[row.content_type, row.id, source] = row


@dataclass
class MemoryDocuments:
    rows: dict[tuple[str, int], Document] = field(default_factory=dict)

    fragments: dict[tuple[str, int, str, str], FragmentRecord] = field(default_factory=dict)

    def save_fragment(self, fragment: FragmentRecord) -> None:
        self.fragments[fragment.table, fragment.id, fragment.kind, fragment.part_key] = fragment

    def save(self, doc: Document) -> None:
        self.rows[doc.table, doc.id] = doc


@dataclass
class MemoryFacts:
    rows: dict[tuple[str, int, str, str, str], Fact] = field(default_factory=dict)

    def save(self, fact: Fact) -> None:
        key = (fact.table, fact.id, str(fact.source_url), fact.feature, str(fact.value))
        previous = self.rows.get(key)
        if previous is None or previous.checked_at <= fact.checked_at:
            self.rows[key] = fact


@dataclass
class MemoryEmbeddings:
    rows: dict[tuple[str, EmbeddingKind, str, int, str], CardEmbedding] = field(default_factory=dict)

    def cached(self, model_key: str, *, kind: EmbeddingKind = "catalog") -> Iterator[tuple[str, int, str, list[float]]]:
        for (model, stored_kind, table, item_id, _), row in self.rows.items():
            if model == model_key and stored_kind == kind:
                yield table, item_id, row.text_hash, row.vector

    def save_batch(self, model_key: str, batch: list[CardEmbedding], *, kind: EmbeddingKind = "catalog") -> None:
        for row in batch:
            part = row.text_hash[:16] if kind == "chunk" else "card"
            self.rows[model_key, kind, row.table, row.item_id, part] = row



class CountingEncoder:
    def __init__(self, model_name: str = "test-1024"):
        self.model_name = model_name
        self.texts = []

    def encode(self, texts: list[str]) -> np.ndarray:
        self.texts.extend(texts)
        vectors = np.zeros((len(texts), 1024), dtype=np.float32)
        vectors[:, -1] = 1
        return vectors
