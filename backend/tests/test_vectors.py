import numpy as np
from ivi_ml.catalog import load_catalog

from src.web.repositories.catalog import CatalogRow, PostgresCatalogRepository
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


def test_vectors_are_reused_by_model_card_and_text_hash(database):
    rows = [CatalogRow(table, 42, table, "Текст", [], [], [], None, [], None, None)
            for table in ("movie", "compilation")]
    PostgresCatalogRepository(database).replace(rows, source_name="vector-test", source_sha256="v1")
    items = load_catalog(rows, {"genres": {}})
    model = CountingEncoder()
    embeddings = PostgresEmbeddingRepository(database)
    with database.transaction():
        first = embeddings.get_or_build(items, model)
        second = embeddings.get_or_build(list(reversed(items)), model)
    assert len(model.texts) == 2
    np.testing.assert_array_equal(first[::-1], second)
    changed = [CatalogRow(**(vars(rows[0]) | {"synopsis": "Новая версия"})), rows[1]]
    with database.transaction():
        embeddings.get_or_build(load_catalog(changed, {"genres": {}}), model)
    assert len(model.texts) == 3 and "Новая версия" in model.texts[-1]
