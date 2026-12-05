"""Small repository adapters for exercising application services without PostgreSQL."""
from collections.abc import Iterator
from dataclasses import dataclass, field

from src.ports.embeddings import CardEmbedding
from src.ports.enrichment import Document, Fact, RawRecord


@dataclass
class MemoryRawRecords:
    rows: dict[tuple[str, int, str], RawRecord] = field(default_factory=dict)

    def save(self, row: RawRecord, source: str) -> None:
        self.rows[row.content_type, row.id, source] = row


@dataclass
class MemoryDocuments:
    rows: dict[tuple[str, int], Document] = field(default_factory=dict)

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
    rows: dict[tuple[str, str, int], CardEmbedding] = field(default_factory=dict)

    def cached(self, model_key: str) -> Iterator[tuple[str, int, str, list[float]]]:
        for (model, table, item_id), row in self.rows.items():
            if model == model_key:
                yield table, item_id, row.text_hash, row.vector

    def save_batch(self, model_key: str, batch: list[CardEmbedding]) -> None:
        for row in batch:
            self.rows[model_key, row.table, row.item_id] = row
