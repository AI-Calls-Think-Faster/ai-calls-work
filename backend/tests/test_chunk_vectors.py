import json
import sys
from hashlib import sha256

import numpy as np
import pytest
from fastapi.testclient import TestClient
from ivi_ml.catalog import load_catalog
from ivi_ml.retrieval import catalog_chunks

from repository_fakes import CountingEncoder
from scripts import import_chunk_vectors
from src.core.config import Settings
from src.db.enrichment import verify_sha256sums
from src.ports.catalog import CatalogRow
from src.ports.enrichment import FragmentRecord
from src.services import ml
from src.services.chunk_bundle import import_chunk_bundle
from src.services.embeddings import BATCH_SIZE, DIMENSIONS
from src.web.app import create_app
from src.web.lifespans import lifespan_app
from src.web.routers.health import health_router
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.documents import PostgresDocumentRepository
from src.web.repositories.embeddings import PostgresEmbeddingRepository


def record(text, table="movie"):
    digest = sha256(text.encode()).hexdigest()
    return dict(table=table, id=44001, text=text, text_hash=digest, part_key=digest[:16])


def write_bundle(path, records, vectors):
    metadata = path / "chunks.jsonl"
    metadata.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    matrix = path / "chunks.npy"
    np.save(matrix, vectors)
    return metadata, matrix


def test_import_and_incremental_f2_startup(database, settings, monkeypatch, tmp_path):
    catalog = PostgresCatalogRepository(database)
    rows = [CatalogRow(table, 44001, "Тайтл", "История", [], [], [], None, [], None, None)
            for table in ("movie", "compilation")]
    catalog.replace(rows, source_name="chunks-test", source_sha256="v1")
    documents = PostgresDocumentRepository(database)
    plot = FragmentRecord(table="movie", id=44001, kind="plot", part_key="ruwiki",
                          body="Старый сюжет.", source_url="https://ru.wikipedia.org/wiki/Test")
    documents.save_fragment(plot)
    items = load_catalog(catalog.fetch_all(), {"genres": {}})
    items = ml.attach_enrichment(items, documents.fragments(), [])
    texts, owners = catalog_chunks(items)
    vectors = np.eye(len(texts), DIMENSIONS, dtype=np.float16)
    records = [record(text, items[owner].table) for text, owner in zip(texts, owners, strict=True)]
    metadata, matrix = write_bundle(tmp_path, records[::-1], vectors[::-1])
    encoder = CountingEncoder(settings.embedding_model)
    monkeypatch.setattr(ml, "Embedder", lambda _: encoder)
    sums = "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (metadata, matrix))
    (tmp_path / "SHA256SUMS").write_text(sums)
    monkeypatch.setattr(import_chunk_vectors, "get_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["import_chunk_vectors", str(metadata), str(matrix)])

    for _ in range(2):
        import_chunk_vectors.main()
        count = database.execute("SELECT count(*) FROM content_embeddings WHERE model_key=%s AND kind='chunk'",
                                 (encoder.model_name,)).fetchone()
        assert count == (len(texts),)
        retriever = ml.build_search_service(settings, dense=True, check=False).retriever
        assert retriever.dense_index == "chunks" and retriever.extra_weight == 0
        np.testing.assert_array_equal(retriever.chunks.vectors, vectors)
        np.testing.assert_array_equal(retriever.chunks.owner, owners)
        assert not encoder.texts
    assert [row["kind"] for row in documents.fragments()] == ["plot"]
    documents.save_fragment(plot.model_copy(update={"body": "Новый сюжет."}))
    query_vector = np.zeros(DIMENSIONS, dtype=np.float32)
    query_vector[-1] = 1
    for _ in range(2):
        retriever = ml.build_search_service(settings, dense=True, check=False).retriever
        scores = retriever.chunks.item_scores(query_vector, len(items))
        assert dict(zip([item.key for item in retriever.items], scores)) == {"movie:44001": 1, "compilation:44001": 0}
    assert encoder.texts == ["Новый сюжет."]


@pytest.mark.parametrize("defect", ["hash", "part", "duplicate", "missing_row", "extra_row", "nan", "dtype", "shape"])
def test_invalid_bundle_rolls_back(database, tmp_path, defect):
    catalog = PostgresCatalogRepository(database)
    row = CatalogRow("movie", 44001, "Тайтл", "", [], [], [], None, [], None, None)
    catalog.replace([row], source_name="rollback-test", source_sha256="v1")
    records = [record(f"Строка {i}") for i in range(BATCH_SIZE + 1)]
    vectors = np.ones((len(records), DIMENSIONS), dtype=np.float16)
    if defect == "hash":
        records[-1]["text_hash"] = "0" * 64
    elif defect == "part":
        records[-1]["part_key"] = "0" * 16
    elif defect == "duplicate":
        records[-1] = records[0]
    elif defect == "missing_row":
        records.pop()
    elif defect == "extra_row":
        records.append(record("Ещё одна"))
    elif defect == "nan":
        vectors[-1, 0] = np.nan
    elif defect == "dtype":
        vectors = vectors.astype(np.float32)
    elif defect == "shape":
        vectors = vectors[:, :1]
    metadata, matrix = write_bundle(tmp_path, records, vectors)
    with pytest.raises(ValueError), database.transaction():
        import_chunk_bundle(metadata, matrix, "invalid-bundle", PostgresEmbeddingRepository(database))
    assert database.execute("SELECT count(*) FROM content_embeddings WHERE model_key='invalid-bundle'").fetchone() == (0,)
    assert database.execute("SELECT count(*) FROM content_fragments WHERE part_key=%s",
                            (records[0]["part_key"],)).fetchone() == (0,)


def test_checksums_verify_both_files_before_import(tmp_path):
    files = write_bundle(tmp_path, [record("Текст")], np.ones((1, DIMENSIONS), dtype=np.float16))
    sums = tmp_path / "SHA256SUMS"
    sums.write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  ./{p.name}\n" for p in files))
    verify_sha256sums(sums, files)
    files[1].write_bytes(b"other matrix")
    with pytest.raises(ValueError, match="chunks.npy"):
        verify_sha256sums(sums, files)


def test_f2_is_the_default(monkeypatch):
    monkeypatch.delenv("SEARCH_DENSE", raising=False)
    assert Settings(_env_file=None).search_dense


@pytest.mark.parametrize("missing", [500, 501])
def test_chunk_encoding_limit(database, settings, monkeypatch, caplog, missing):
    rows = [CatalogRow("movie", i, f"Фильм {i}", "", [], [], [], None, [], None, None)
            for i in range(1, missing + 1)]
    PostgresCatalogRepository(database).replace(rows, source_name="cache-limit", source_sha256="v1")
    settings.search_dense = True
    encoder = CountingEncoder(f"test-cache-limit-{missing}")
    settings.embedding_model = encoder.model_name
    if missing == 501:
        monkeypatch.setattr(ml, "Embedder", lambda _: pytest.fail("Fallback must skip model loading"))
    else:
        monkeypatch.setattr(ml, "Embedder", lambda _: encoder)
    app = create_app(settings, (health_router,), lifespan=lifespan_app)
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")
        assert response.status_code == 200
        retriever = app.state.search.service.retriever
        if missing == 501:
            assert response.json() == {"healthy": True, "mode": "b", "fallback_reason": "chunk_cache_mismatch"}
            assert retriever.dense_index == "off" and retriever.extra_weight > 0
            assert "501" in caplog.text
        else:
            assert response.json() == {"healthy": True, "mode": "f2"}
    expected_count = missing if missing == 500 else 0
    assert len(encoder.texts) == expected_count
    assert database.execute(
        "SELECT count(*) FROM content_embeddings WHERE model_key = %s AND kind = 'chunk'",
        (settings.embedding_model,),
    ).fetchone() == (expected_count,)
