"""Import raw Ivi JSONL or the team's documents and facts into the migrated database."""
import argparse
from pathlib import Path

from src.db import connect
from src.db.enrichment import read_records
from src.ports.enrichment import Document, EpisodeDurationRecord, Fact, FragmentRecord, RawRecord, TitleRecord
from src.services.enrichment import EnrichmentImporter
from src.web.repositories.documents import PostgresDocumentRepository
from src.web.repositories.dump_features import PostgresTitleFeaturesRepository
from src.web.repositories.episode_durations import PostgresEpisodeDurationRepository
from src.web.repositories.facts import PostgresFactRepository
from src.web.repositories.raw_records import PostgresRawRecordRepository



def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ivi", type=Path)
    parser.add_argument("--documents", type=Path)
    parser.add_argument("--facts", type=Path)
    parser.add_argument("--titles", type=Path)
    parser.add_argument("--chunks", type=Path)
    parser.add_argument("--episode-durations", type=Path)
    args = parser.parse_args()
    if not any((args.ivi, args.documents, args.facts, args.titles, args.chunks, args.episode_durations)):
        parser.error("Укажите хотя бы один файл")
    with connect() as conn:
        if args.titles:
            PostgresTitleFeaturesRepository(conn).save_all(read_records(args.titles, TitleRecord))
        if args.chunks:
            PostgresDocumentRepository(conn).save_fragments(read_records(args.chunks, FragmentRecord))
        if args.episode_durations:
            PostgresEpisodeDurationRepository(conn).save_all(read_records(args.episode_durations, EpisodeDurationRecord))
        importer = EnrichmentImporter(
            PostgresRawRecordRepository(conn), PostgresDocumentRepository(conn), PostgresFactRepository(conn),
        )
        importer.execute(
            snapshots=read_records(args.ivi, RawRecord) if args.ivi else (),
            documents=read_records(args.documents, Document) if args.documents else (),
            facts=(fact for fact in read_records(args.facts, Fact)
                   if fact.feature not in {"character_role", "character_relationship"}) if args.facts else (),
        )


if __name__ == "__main__":
    main()
