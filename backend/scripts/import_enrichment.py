"""Import raw Ivi JSONL or the team's documents and facts into the migrated database."""
import argparse
from pathlib import Path

from src.db import connect
from src.db.enrichment import Document, Fact, RawRecord, read_records, store_document, store_fact, store_raw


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
            for row in read_records(args.ivi, RawRecord):
                store_raw(conn, row, "ivi")
        if args.documents:
            for doc in read_records(args.documents, Document):
                store_document(conn, doc)
        if args.facts:
            for fact in read_records(args.facts, Fact):
                store_fact(conn, fact)


if __name__ == "__main__":
    main()
