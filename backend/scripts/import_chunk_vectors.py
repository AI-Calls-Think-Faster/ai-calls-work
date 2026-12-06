"""Импорт подготовленного ML-командой комплекта chunks.jsonl + chunks.npy для поиска F2."""
import argparse
from pathlib import Path

from src.core.config import get_settings
from src.db import connect
from src.db.enrichment import verify_sha256sums
from src.services.chunk_bundle import import_chunk_bundle
from src.web.repositories.embeddings import PostgresEmbeddingRepository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path, help="chunks.jsonl")
    parser.add_argument("matrix", type=Path, help="chunks.npy")
    parser.add_argument("--checksums", type=Path, help="По умолчанию SHA256SUMS рядом с chunks.jsonl")
    args = parser.parse_args()
    verify_sha256sums(args.checksums or args.metadata.with_name("SHA256SUMS"), (args.metadata, args.matrix))
    settings = get_settings()
    with connect(settings.postgres) as conn:
        cache = PostgresEmbeddingRepository(conn)
        cache.lock_catalog(settings.embedding_model)
        count = import_chunk_bundle(args.metadata, args.matrix, settings.embedding_model, cache)
    print(f"Импортировано векторов: {count}. Модель: {settings.embedding_model}")


if __name__ == "__main__":
    main()
