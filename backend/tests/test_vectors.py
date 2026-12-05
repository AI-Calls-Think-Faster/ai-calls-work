import numpy as np
import pytest
from ivi_ml.catalog import load_catalog

from repository_fakes import MemoryEmbeddings
from src.ports.catalog import CatalogRow
from src.services.embeddings import catalog_vectors
from src.web.repositories.catalog import PostgresCatalogRepository
from src.web.repositories.embeddings import PostgresEmbeddingRepository


class CountingEncoder:
    model_name = "test-1024"

    def __init__(self):
        self.texts = []

    def encode(self, texts):
        self.texts.extend(texts)
        vectors = np.zeros((len(texts), 1024), dtype=np.float32)
        vectors[:, 0] = 1
        return vectors


def catalog_rows():
    return [CatalogRow(table, 42, table, "Текст", [], [], [], None, [], None, None)
            for table in ("movie", "compilation")]


def test_vectors_are_reused_by_model_card_and_text_hash(database):
    rows = catalog_rows()
    PostgresCatalogRepository(database).replace(rows, source_name="vector-test", source_sha256="v1")
    items = load_catalog(rows, {"genres": {}})
    model = CountingEncoder()
    embeddings = PostgresEmbeddingRepository(database)
    with database.transaction():
        first = catalog_vectors(items, model, embeddings)
        second = catalog_vectors(list(reversed(items)), model, embeddings)
    assert len(model.texts) == 2
    np.testing.assert_array_equal(first[::-1], second)
    changed = [CatalogRow(**(vars(rows[0]) | {"synopsis": "Новая версия"})), rows[1]]
    with database.transaction():
        catalog_vectors(load_catalog(changed, {"genres": {}}), model, embeddings)
    assert len(model.texts) == 3 and "Новая версия" in model.texts[-1]


def test_vector_cache_without_database_separates_models_and_rejects_bad_dimensions():
    items = load_catalog(catalog_rows(), {"genres": {}})
    cache = MemoryEmbeddings()
    encoder = CountingEncoder()
    catalog_vectors(items, encoder, cache)
    catalog_vectors(items, encoder, cache)
    assert len(encoder.texts) == 2

    encoder.model_name = "second-model"
    catalog_vectors(items, encoder, cache)
    assert len(encoder.texts) == 4
    assert len(cache.rows) == 4

    class BadEncoder(CountingEncoder):
        model_name = "bad-model"

        def encode(self, texts):
            return np.zeros((len(texts), 2))

    with pytest.raises(ValueError, match="1024"):
        catalog_vectors(items, BadEncoder(), cache)
    assert len(cache.rows) == 4
