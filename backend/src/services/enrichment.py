from collections.abc import Iterable
from dataclasses import dataclass

from src.ports.enrichment import (
    Document, DocumentRepository, Fact, FactRepository, FragmentRecord, RawRecord, RawRecordRepository,
)


@dataclass(frozen=True)
class EnrichmentImporter:
    raw_records: RawRecordRepository
    documents: DocumentRepository
    facts: FactRepository

    def execute(
        self, *, snapshots: Iterable[RawRecord] = (),
        documents: Iterable[Document] = (), fragments: Iterable[FragmentRecord] = (),
        facts: Iterable[Fact] = (),
    ) -> None:
        for record in snapshots:
            self.raw_records.save(record, "ivi")
        for document in documents:
            snapshot = RawRecord(content_type=document.table, id=document.id, url=document.source_url,
                                 payload=document.model_dump(mode="json"))
            self.raw_records.save(snapshot, "elisey")
            self.documents.save(document)
        for fragment in fragments:
            self.documents.save_fragment(fragment)
        for fact in facts:
            self.facts.save(fact)
