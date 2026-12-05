"""Import raw Ivi JSONL or the team's documents and facts into the migrated database."""
import argparse
from pathlib import Path

from src.db import connect
from src.db.enrichment import Document, Fact, RawRecord, read_records
from src.web.repositories.documents import PostgresDocumentRepository
from src.web.repositories.facts import PostgresFactRepository
from src.web.repositories.raw_records import PostgresRawRecordRepository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ivi", type=Path)
    parser.add_argument("--documents", type=Path)
    parser.add_argument("--facts", type=Path)
    args = parser.parse_args()
    if not any((args.ivi, args.documents, args.facts)):
        parser.error("Укажите хотя бы один файл")
    with connect() as conn:
        if args.ivi:
            snapshots = PostgresRawRecordRepository(conn)
            for row in read_records(args.ivi, RawRecord):
                snapshots.save(row, "ivi")
        if args.documents:
            documents = PostgresDocumentRepository(conn)
            for doc in read_records(args.documents, Document):
                documents.save(doc)
        if args.facts:
            facts = PostgresFactRepository(conn)
            for fact in read_records(args.facts, Fact):
                facts.save(fact)


if __name__ == "__main__":
    main()
