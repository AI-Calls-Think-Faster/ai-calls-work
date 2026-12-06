"""Фильтры каталога, BM25, исключения и маршруты отбора — на игрушечном каталоге, без модели."""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("snowballstemmer")

from ivi_ml.catalog import CatalogItem, matches  # noqa: E402
from ivi_ml.contracts import SceneDescription, SearchFilters, SearchQuery  # noqa: E402
from ivi_ml.query_parser import normalize  # noqa: E402
from ivi_ml.enrichment import Fragment  # noqa: E402
from ivi_ml.retrieval import (  # noqa: E402
    CHUNK_CHARS, ChunkIndex, Retriever, catalog_chunks, item_chunks, pack_sentences, semantic_text, tokenize,
)
from ivi_ml.vocab import load_vocab  # noqa: E402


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
    assert r.trace["embedding_model"] == "fake/bow"
    assert list(tmp_path.glob("fake__bow-*.npy"))  # векторы каталога закэшированы
    assert r.trace["dense_index"] == "chunks"


def test_chunks_pack_by_sentences_and_include_external_plot():
    long = " ".join(f"Предложение номер {i} про долгую дорогу." for i in range(40))
    assert all(len(p) <= CHUNK_CHARS for p in pack_sentences(long)) and len(pack_sentences(long)) > 1
    plot = Fragment("plot", "imdb:plot:1", "A bear cub befriends a hare.", lang="en")
    trivia = Fragment("slogan", "x", "Слоган не идёт в чанки.")
    chunks = item_chunks(replace(CATALOG[0], fragments=(plot, trivia, plot)))
    assert chunks == ["Небо. Лётчики-истребители ведут воздушные бои над морем.", "A bear cub befriends a hare."]


def test_chunk_index_scores_title_by_its_best_chunk():
    # Описание Иви про лётчиков, а сцена с медвежонком — только во внешнем сюжете.
    sky = replace(CATALOG[0], fragments=(Fragment("plot", "p", "Пилоты спасают медвежонка, дружба на всю жизнь."),))
    catalog = [sky, *CATALOG[1:]]
    r = Retriever(catalog, embedder=FakeEmbedder(), index_dir=Path("unused"),
                  chunks=ChunkIndex(*_encode_chunks(catalog))).search(
        query("semantic", required_semantic=["дружба медвежонка"]), method="dense")
    assert {h.item.id for h in r.hits[:2]} == {1, 4}  # у «Неба» дружба только во внешнем тексте
    cards = Retriever(CATALOG, embedder=FakeEmbedder(), index_dir=Path("unused"),
                      vectors=FakeEmbedder().encode([it.doc_text() for it in CATALOG]))
    assert cards.dense_index == "cards"
    with pytest.raises(ValueError):
        Retriever(CATALOG, vectors=np.zeros((6, 6)), chunks=ChunkIndex(np.zeros((0, 6)), np.zeros(0)))


def _encode_chunks(catalog):
    texts, owner = catalog_chunks(catalog)
    return FakeEmbedder().encode(texts), owner


# --- история просмотров (docs/ivi/06-watch-history.md) ------------------------------------

def test_watched_removed_before_limit_in_filters_route():
    q = query("filters", filters={"content_type": "movie", "age_max": 12})
    r = Retriever(CATALOG).search(q, k=1, excluded_catalog_keys={"movie:4"})
    assert [h.item.id for h in r.hits] == [1]  # следующий по рейтингу занял место просмотренного
    assert r.trace["watch_history_status"] == "applied" and r.trace["excluded_watched"] == 1
    assert r.trace["semantic_calls"] == 0


def test_watched_removed_in_semantic_and_hybrid_routes():
    for route, filters in (("semantic", {}), ("hybrid", {"genres": ["Военные"]})):
        q = query(route, filters=filters, required_semantic=["бои на истребителях"])
        r = Retriever(CATALOG).search(q, excluded_catalog_keys=[("movie", 1)])
        assert 1 not in [h.item.id for h in r.hits] and r.trace["excluded_watched"] == 1


def test_title_search_and_identify_keep_watched():
    retriever = Retriever(CATALOG)
    by_title = retriever.search(query("filters", filters={"title": "Небо"}), excluded_catalog_keys={"movie:1"})
    assert [h.item.id for h in by_title.hits] == [1] and by_title.trace["watch_history_status"] == "skipped"
    scene = query("semantic", intent="identify", required_semantic=["воздушные бои"])
    found = retriever.search(scene, excluded_catalog_keys={"movie:1"})
    assert found.hits[0].item.id == 1 and found.trace["excluded_watched"] == 0


@pytest.mark.parametrize("history", [set(), {"movie:1"}])
def test_similarity_uses_reference_synopsis_but_excludes_reference_before_limit(history):
    similar = item(7, "Рыцари неба", "Лётчики-истребители ведут воздушные бои.", genres=("Военные",))
    retriever = Retriever([CATALOG[0], similar])
    q, _ = normalize({"references": [{"title": "  НЕБО "}]}, load_vocab())
    found = retriever.search(q, k=1, excluded_catalog_keys=history)
    by_title = retriever.search(query("filters", filters={"title": "Небо"}), k=1, excluded_catalog_keys=history)
    assert [h.item.key for h in found.hits] == ["movie:7"]
    assert [h.item.key for h in by_title.hits] == ["movie:1"]


def test_reference_year_and_type_preserve_same_title_from_another_table():
    same_name = item(1, "Небо", CATALOG[0].synopsis, table="compilation", years=(2021,))
    retriever = Retriever([CATALOG[0], same_name])
    q, _ = normalize({"references": [{"title": "Небо", "year": 2010, "content_type": "movie"}]}, load_vocab())
    assert [h.item.key for h in retriever.search(q).hits] == ["compilation:1"]


def test_same_id_in_other_table_is_not_excluded():
    catalog = CATALOG + [item(1, "Небо. Сериал", "Лётчики-истребители снова в бою.", table="compilation",
                              genres=("Военные",), cats=("Сериалы",))]
    q = query("semantic", required_semantic=["истребители"])
    r = Retriever(catalog).search(q, excluded_catalog_keys={"movie:1"})
    assert [h.item.key for h in r.hits] == ["compilation:1"]


def test_all_watched_gives_empty_with_countable_trace():
    q = query("filters", filters={"genres": ["Военные"]})
    r = Retriever(CATALOG).search(q, excluded_catalog_keys={"movie:1"})
    assert r.hits == [] and r.trace["candidates_after_filter"] == r.trace["excluded_watched"] == 1


def test_empty_and_unavailable_history_give_base_results():
    q = query("filters", filters={"genres": ["Военные"]})
    retriever = Retriever(CATALOG)
    empty = retriever.search(q, excluded_catalog_keys=set())
    failed = retriever.search(q, excluded_catalog_keys={"movie:1"}, watch_history_unavailable=True)
    assert [h.item.id for h in empty.hits] == [h.item.id for h in failed.hits] == [1]
    assert (empty.trace["watch_history_status"], failed.trace["watch_history_status"]) == ("empty", "unavailable")


def test_excluded_genre_drops_titles_with_it_and_without_genres():
    f = SearchFilters(excluded_genres=["Ужасы"])
    assert 3 not in [it.id for it in CATALOG if matches(it, f)]
    assert not matches(item(9, "Без жанров", "…", genres=()), f)


def test_filter_groups_are_or_between_groups_and_and_inside():
    q = query("filters", filter_alternatives=[
        SearchFilters(origin_country=["Франция"], genres=["Комедии"]), SearchFilters(genres=["Ужасы"])])
    assert {h.item.id for h in Retriever(CATALOG).search(q, k=10).hits} == {2, 3}


def test_exact_title_hides_titles_that_only_contain_it():
    catalog = [*CATALOG, item(7, "Небо в алмазах", "Комедия о мечтах.", genres=("Комедии",))]
    hits = Retriever(catalog).search(query("filters", filters={"title": "небо"}), k=10).hits
    assert [h.item.id for h in hits] == [1]
