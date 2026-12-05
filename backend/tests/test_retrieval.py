"""Фильтры каталога, BM25, исключения и маршруты отбора — на игрушечном каталоге, без модели."""
import numpy as np
import pytest

pytest.importorskip("snowballstemmer")

from src.ml.catalog import CatalogItem, matches  # noqa: E402
from src.ml.retrieval import Retriever, semantic_text, tokenize  # noqa: E402
from src.web.schemas.search import SceneDescription, SearchFilters, SearchQuery  # noqa: E402


def item(id_, title, synopsis, *, table="movie", years=(2010,), genres=("Драмы",), cats=("Фильмы",),
         age=12, country="Россия", rating=7.0):
    return CatalogItem(table, id_, title, synopsis, tuple(years), tuple(genres), tuple(cats),
                       age, country, rating, None)


CATALOG = [
    item(1, "Небо", "Лётчики-истребители ведут воздушные бои над морем.", genres=("Военные",), rating=7.5),
    item(2, "Код", "Айтишники запускают стартап и попадают в нелепые истории.", genres=("Комедии",),
         country="Франция", years=(1995,)),
    item(3, "Тени", "Призраки и ужасы старого дома.", genres=("Ужасы",), age=18, rating=6.0),
    item(4, "Мишка", "Добрый мультфильм о дружбе медвежонка и зайца.", genres=("Для детей",),
         cats=("Мультфильмы",), age=0, rating=8.1),
    item(5, "Любовь в Сеуле", "Романтическая история двух студентов.", table="compilation",
         years=(2016, 2017), genres=("Мелодрамы",), cats=("Сериалы",), country="Южная Корея"),
    item(6, "Без рейтинга", "Комедия без возрастной метки.", genres=("Комедии",), age=None, rating=None),
]


def query(route="hybrid", **kw):
    filters = kw.pop("filters", {})
    return SearchQuery(route=route, filters=SearchFilters(**filters), **kw)


def test_stems_match_word_forms():
    assert set(tokenize("истребитель")) == set(tokenize("истребители"))
    assert "фильм" not in " ".join(tokenize("фильмы про бои"))


def test_filters_all_genres_any_country_first_season_year():
    f = SearchFilters(genres=["Комедии"], origin_country=["Франция", "Италия"], year_from=1990, year_to=1999)
    assert [it.id for it in CATALOG if matches(it, f)] == [2]
    # сериал 2016–2017 «вышел» в 2016: в диапазон 2017+ не попадает
    assert not matches(CATALOG[4], SearchFilters(year_from=2017))


def test_unknown_age_or_rating_does_not_pass():
    assert not matches(CATALOG[5], SearchFilters(age_max=6))
    assert not matches(CATALOG[5], SearchFilters(rating_min=5))


def test_filters_route_sorts_by_rating_without_semantic_calls():
    r = Retriever(CATALOG).search(query("filters", filters={"content_type": "movie", "age_max": 12}))
    assert [h.item.id for h in r.hits] == [4, 1, 2]
    assert r.trace["semantic_calls"] == 0 and r.trace["candidates_after_filter"] == 3


def test_semantic_route_finds_by_word_forms():
    r = Retriever(CATALOG).search(query("semantic", required_semantic=["бои на истребителях"]), method="bm25")
    assert r.hits[0].item.id == 1 and r.trace["dense"] == "off"


def test_bm25_does_not_rank_documents_without_shared_stems():
    r = Retriever(CATALOG).search(query("semantic", required_semantic=["истребители"]), method="bm25")
    assert [h.item.id for h in r.hits] == [1]


def test_excluded_phrase_removes_genre_and_text_hits():
    r = Retriever(CATALOG).search(query("semantic", required_semantic=["старый дом"], excluded_semantic=["ужасы"]))
    assert 3 not in [h.item.id for h in r.hits] and r.trace["excluded"] == 1


def test_hybrid_searches_only_inside_filtered_pool():
    q = query("hybrid", filters={"genres": ["Комедии"]}, required_semantic=["бои на истребителях"])
    r = Retriever(CATALOG).search(q, method="bm25")
    assert all("Комедии" in h.item.genres for h in r.hits)


def test_scene_goes_into_semantic_text():
    q = query("semantic", intent="identify",
              scene=SceneDescription(setting=["пустыня"], actions=["прыгает с поезда"]))
    assert "пустыня" in semantic_text(q) and "прыгает с поезда" in semantic_text(q)


class FakeEmbedder:
    """Вектор = мешок слов по фиксированному словарю: проверяет слияние, не качество модели."""

    model_name = "fake/bow"
    VOCAB = ["бо", "истребител", "айтишник", "дружб", "медвежонк", "романтическ"]

    def encode(self, texts, batch_size=32):
        out = np.zeros((len(texts), len(self.VOCAB)), dtype=np.float32)
        for row, text in enumerate(texts):
            stems = tokenize(text)
            for col, v in enumerate(self.VOCAB):
                out[row, col] = sum(s.startswith(v) for s in stems)
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)


def test_rrf_merges_both_lists_and_counts_one_semantic_call(tmp_path):
    r = Retriever(CATALOG, embedder=FakeEmbedder(), index_dir=tmp_path).search(
        query("semantic", required_semantic=["дружба медвежонка"]), method="rrf")
    assert r.hits[0].item.id == 4 and set(r.hits[0].ranks) == {"bm25", "dense"}
    assert r.trace["semantic_calls"] == 1 and r.trace["method"] == "bm25+dense"
    assert list(tmp_path.glob("fake__bow-*.npy"))  # векторы каталога закэшированы
