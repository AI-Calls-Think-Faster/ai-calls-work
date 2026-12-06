"""Import raw Ivi JSONL or the team's documents and facts into the migrated database."""
import argparse
from pathlib import Path

from src.db import connect
from src.db.enrichment import read_records, verify_manifest
from src.ports.enrichment import Document, Fact, FragmentRecord, RawRecord
from src.services.enrichment import EnrichmentImporter
from src.web.repositories.documents import PostgresDocumentRepository
from src.web.repositories.facts import PostgresFactRepository
from src.web.repositories.raw_records import PostgresRawRecordRepository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ivi", type=Path)
    parser.add_argument("--documents", type=Path)
    parser.add_argument("--chunks", type=Path, help="rag_chunks.jsonl")
    parser.add_argument("--facts", type=Path)
    parser.add_argument("--manifest", type=Path, help="Сверить SHA-256 всех указанных файлов до импорта")
    args = parser.parse_args()
    inputs = [p for p in (args.ivi, args.documents, args.chunks, args.facts) if p is not None]
    if not inputs:
        parser.error("Укажите хотя бы один файл")
    if args.manifest:
        verify_manifest(args.manifest, inputs)
    with connect() as conn:
        importer = EnrichmentImporter(
            PostgresRawRecordRepository(conn), PostgresDocumentRepository(conn), PostgresFactRepository(conn),
        )
        importer.execute(
            snapshots=read_records(args.ivi, RawRecord) if args.ivi else (),
            documents=read_records(args.documents, Document) if args.documents else (),
            fragments=read_records(args.chunks, FragmentRecord) if args.chunks else (),
            facts=read_records(args.facts, Fact) if args.facts else (),
        )


if __name__ == "__main__":
    main()
