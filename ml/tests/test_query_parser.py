"""Нормализация ответа парсера и выбор маршрута — без сети."""
import pytest

from ivi_ml.query_parser import PARSER_SCHEMA, build_system_prompt, load_vocab, normalize


def answer(**overrides):
    base = {
        "intent": "recommend",
        "filters": {
            "title": None, "content_type": None, "genres": [], "categories": [], "origin_country": [],
            "year_from": None, "year_to": None, "age_max": None, "rating_min": None,
        },
        "persons": [], "required_semantic": [], "excluded_semantic": [], "preferences": [],
        "scene": None, "clarification": None, "source_phrases": [],
    }
    filters = overrides.pop("filters", {})
    base["filters"].update(filters)
    base.update(overrides)
    return base


@pytest.fixture(scope="module")
def vocab():
    return load_vocab()


def test_filters_only_query_goes_to_sql_route(vocab):
    q, notes = normalize(answer(filters={"genres": ["Комедии"], "origin_country": ["Франция"]}), vocab)
    assert q.route == "filters" and q.filters.genres == ["Комедии"] and not notes


def test_genre_spelling_variant_maps_to_canonical(vocab):
    q, _ = normalize(answer(filters={"genres": ["комедия", "Комедийные"]}), vocab)
    assert q.filters.genres == ["Комедии"]


def test_unknown_genre_becomes_preference_not_filter(vocab):
    q, notes = normalize(answer(filters={"genres": ["Ситком"]}), vocab)
    assert q.filters.genres == [] and "ситком" in q.preferences and q.route == "semantic"
    assert notes


def test_unknown_country_is_dropped(vocab):
    q, notes = normalize(answer(filters={"origin_country": ["Атлантида", "франция"]}), vocab)
    assert q.filters.origin_country == ["Франция"] and len(notes) == 1


def test_semantic_plus_filters_is_hybrid(vocab):
    q, _ = normalize(answer(filters={"genres": ["Комедии"]}, required_semantic=["про айтишников"]), vocab)
    assert q.route == "hybrid"


def test_inverted_years_require_clarification(vocab):
    q, _ = normalize(answer(filters={"year_from": 1999, "year_to": 1990}), vocab)
    assert (q.filters.year_from, q.filters.year_to) == (1999, 1990) and q.clarification


def test_year_outside_catalog_is_kept_for_empty_result(vocab):
    # «Французская комедия до 1900 года» должна честно дать пустую выдачу, а не сдвинуть год.
    q, _ = normalize(answer(filters={"year_to": 1899, "genres": ["Комедии"]}), vocab)
    assert q.filters.year_to == 1899


def test_scene_dropped_for_recommend(vocab):
    scene = {"setting": ["поезд"], "era": None, "characters": [], "actions": [], "objects": [], "quotes": []}
    q, _ = normalize(answer(scene=scene), vocab)
    assert q.scene is None
    q, _ = normalize(answer(intent="identify", scene=scene), vocab)
    assert q.scene is not None and q.route == "semantic"


def test_type_categories_are_dropped(vocab):
    q, notes = normalize(answer(filters={"categories": ["Фильмы", "Мультфильмы"]}), vocab)
    assert q.filters.categories == ["Мультфильмы"] and notes


def test_schema_is_strict_compatible():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(PARSER_SCHEMA)


def test_prompt_lists_catalog_vocab(vocab):
    prompt = build_system_prompt(vocab)
    assert "Комедии" in prompt and "СССР" in prompt and "Комедийные" not in prompt


def test_prompt_separates_title_search_from_reference_title(vocab):
    # от этого зависит, исключать ли просмотренное (docs/ivi/06-watch-history.md)
    prompt = build_system_prompt(vocab)
    assert "filters.title — только когда ищут конкретный тайтл" in prompt and "похожее на" in prompt
    assert "references" in prompt and "references" in PARSER_SCHEMA["properties"]


def test_reference_is_semantic_and_keeps_its_own_year_and_type(vocab):
    q, _ = normalize(answer(references=[{
        "title": "Небо", "year": 2021, "content_type": "movie",
    }]), vocab)
    assert q.route == "semantic" and q.intent == "recommend"
    assert q.filters.title is None and q.filters.year_from is None and q.filters.content_type is None
    assert q.references[0].model_dump() == {"title": "Небо", "year": 2021, "content_type": "movie"}


@pytest.mark.parametrize("raw_query", ["Хочу не только фильмы, но и сериалы", "Найди «Только фильмы»"])
def test_explicit_type_guard_skips_negation_and_titles(vocab, raw_query):
    q, _ = normalize(answer(), vocab, raw_query=raw_query)
    assert q.filters.content_type is None


def test_filter_groups_keep_pairs_and_route_to_filters(vocab):
    q, _ = normalize(answer(filters={"year_from": 2016}, filter_alternatives=[
        {"origin_country": ["Франция"], "genres": ["Комедии"]},
        {"origin_country": ["Италия"], "genres": ["Драмы"]},
    ]), vocab)
    assert q.route == "filters" and q.clarification is None
    assert [(g.origin_country, g.genres) for g in q.filter_alternatives] == [
        (["Франция"], ["Комедии"]), (["Италия"], ["Драмы"])]


def test_group_with_unknown_value_asks_instead_of_guessing(vocab):
    q, _ = normalize(answer(filter_alternatives=[{"genres": ["Комедии"]}, {"genres": ["Киберпанк-нуар"]}]), vocab)
    assert q.clarification


def test_excluded_genre_from_vocab_is_filter_unknown_goes_to_semantic(vocab):
    q, _ = normalize(answer(filters={"excluded_genres": ["Ужасы", "Слэшеры-про-клоунов"]}), vocab)
    assert q.filters.excluded_genres == ["Ужасы"]
    assert q.excluded_semantic == ["слэшеры-про-клоунов"]


@pytest.mark.parametrize("raw, expected", [
    ("без насилия", "насилия"),
    ("Без сцен насилия", "сцен насилия"),
    ("не про войну", "войну"),
    ("никаких ужасов", "ужасов"),
    ("насилие", "насилие"),
    ("без", "без"),
])
def test_excluded_semantic_drops_leading_negation(vocab, raw, expected):
    """Значение исключения — само содержание: иначе подпись «Без «без насилия»» и проверка «отсутствие «без X»»."""
    q, _ = normalize(answer(excluded_semantic=[raw]), vocab)
    assert q.excluded_semantic == [expected]


def test_explicit_only_series_sets_type_missed_by_model(vocab):
    q, notes = normalize(answer(), vocab, raw_query="Похожее на Небо, только сериалы после 2015")
    assert q.filters.content_type == "compilation" and notes
