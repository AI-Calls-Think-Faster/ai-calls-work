"""Сервис поиска: разбор → отбор → ядро ответа, без LLM (парсер подменён готовым разбором)."""
import asyncio
import re
from pathlib import Path

import pytest

pytest.importorskip("snowballstemmer")

from ivi_ml.catalog import CatalogItem  # noqa: E402
from ivi_ml.contracts import (  # noqa: E402
    Condition, Evidence, InputContext, Interpretation, Reason, SearchFilters, SearchModels, SearchQuery,
    SearchTimings, SearchTrace,
)
from ivi_ml.query_parser import ParseResult, normalize  # noqa: E402
from ivi_ml.retrieval import Retriever  # noqa: E402
from ivi_ml.search import SearchService, build_interpretation  # noqa: E402
from ivi_ml.vocab import load_vocab  # noqa: E402

FRONT_TYPES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "types.ts"


def item(id_, title, synopsis, *, table="movie", years=(2010,), genres=("Драмы",), country="Россия", rating=7.0):
    return CatalogItem(table, id_, title, synopsis, tuple(years), tuple(genres), ("Фильмы",), 12, country,
                       rating, None)


CATALOG = [
    item(1, "Небо", "История военного лётчика. Лётчики-истребители ведут воздушные бои над морем.",
         genres=("Военные",), rating=7.5),
    item(2, "Код", "Айтишники запускают стартап и попадают в нелепые истории.", genres=("Комедии",),
         country="Франция", years=(1995,), rating=6.8),
    item(3, "Париж", "Комедия положений о туристах в Париже.", genres=("Комедии",), country="Франция",
         years=(1997,), rating=7.2),
    item(4, "Сеул", "Романтическая история двух студентов.", table="compilation", years=(2016, 2017),
         genres=("Мелодрамы",), country="Южная Корея"),
]


class FakeParser:
    def __init__(self, data: dict):
        self.query, self.notes = normalize(data, load_vocab())

    async def parse(self, ctx: InputContext) -> ParseResult:
        return ParseResult(query=self.query, model="fake", cached=True, adjustments=self.notes)


def run(data: dict, text: str = "запрос", **kw):
    service = SearchService(FakeParser(data), Retriever(CATALOG))
    return asyncio.run(service.search(InputContext(input_type="text", user_query=text), **kw))


def test_filters_route_confirms_each_condition_by_catalog_field():
    out = run({"filters": {"genres": ["Комедии"], "origin_country": ["Франция"]},
               "source_phrases": ["французские комедии"]}, "Французские комедии")
    assert [(t.table, t.id, t.rank) for t in out.items] == [("movie", 3, 1), ("movie", 2, 2)]
    assert [c.id for c in out.interpretation.hard_filters] == ["f-genres", "f-origin_country"]
    assert out.interpretation.hard_filters[0].source_phrase == "французские комедии"
    reasons = out.items[0].reasons
    assert {r.status for r in reasons} == {"confirmed"}
    assert reasons[1].text == "Страна в каталоге: Франция."
    assert out.trace.route == "filters" and out.trace.semantic_calls == 0
    assert out.trace.candidates_total == 4 and out.trace.candidates_after_filter == 2
    assert [f.label for f in out.trace.filters_applied] == ["Жанр", "Страна"]
    assert out.interpretation.assumptions == [] and out.empty_reason is None


def test_semantic_condition_is_interpreted_with_synopsis_quote():
    out = run({"required_semantic": ["бои на истребителях"]})
    top = out.items[0]
    assert (top.table, top.id) == ("movie", 1)
    assert top.reason == "Лётчики-истребители ведут воздушные бои над морем."
    (reason,) = top.reasons
    assert reason.status == "interpreted" and reason.condition_id == "s-1"
    assert reason.evidence[0].quote == top.reason and reason.evidence[0].url == "https://www.ivi.ru/watch/1"
    assert out.interpretation.assumptions and out.trace.route == "semantic"


def test_summary_quotes_condition_before_soft_preference():
    catalog = [item(9, "Пятница", "Вечер пятницы в офисе. Айтишники спасают сервер от падения.",
                    genres=("Комедии",))]
    service = SearchService(FakeParser({"required_semantic": ["про айтишников"],
                                        "preferences": ["для вечера с друзьями"]}), Retriever(catalog))
    out = asyncio.run(service.search(InputContext(input_type="text", user_query="q")))
    assert out.items[0].reason == "Айтишники спасают сервер от падения."


def test_series_evidence_has_no_invented_link():
    out = run({"required_semantic": ["романтическая история студентов"]})
    top = out.items[0]
    assert top.table == "compilation" and top.reasons[0].evidence[0].url is None


def test_clarification_without_conditions_returns_question_only():
    out = run({"clarification": "Фильм или сериал?"}, "посоветуй что-нибудь")
    assert out.clarification.question == "Фильм или сериал?" and out.clarification.allow_free_text
    assert out.items == [] and out.empty_reason is None
    assert out.trace.route_reason.startswith("Условий в запросе нет")


def test_no_title_matches_all_filters_explains_which():
    out = run({"filters": {"genres": ["Комедии"], "origin_country": ["Южная Корея"]}})
    assert out.items == []
    assert out.empty_reason == "В каталоге нет тайтлов, где выполнены все условия: жанр Комедии, страна Южная Корея."


def test_everything_watched_is_reported_as_history_not_as_empty_catalog():
    out = run({"filters": {"origin_country": ["Франция"]}}, watched_keys={"movie:2", "movie:3"})
    assert out.items == [] and out.trace.watch_history_status == "applied" and out.trace.excluded_watched == 2
    assert out.empty_reason == "Всё подходящее из каталога уже есть в вашей истории просмотров."


def test_conditions_cover_years_persons_scene_references_and_exclusions():
    q = SearchQuery(
        intent="identify",
        filters=SearchFilters(year_from=1990, year_to=1999, age_max=12, rating_min=7),
        persons=["Хабенский"], excluded_semantic=["ужасы"],
        scene={"actions": ["прыгает с поезда"], "setting": ["пустыня"]},
    )
    i = build_interpretation(q)
    assert [(c.field, c.value) for c in i.hard_filters] == [
        ("years", "1990–1999"), ("age_max", "до 12+"), ("rating_min", "от 7")]
    assert [c.id for c in i.semantic_conditions] == ["s-person-1", "s-scene"]
    assert i.semantic_conditions[1].value == "прыгает с поезда, пустыня"
    assert [c.kind for c in i.excluded] == ["exclude"]
    refs = build_interpretation(SearchQuery(filters=SearchFilters(), references=[
        {"title": "Небо", "year": 2021, "content_type": "movie"}]))
    assert refs.preferences[0].value == "Небо (Фильм, 2021)"


def _ts_fields(interface: str) -> set[str]:
    body = re.search(rf"export interface {interface}(?: extends \w+)? \{{(.*?)\n\}}", FRONT_TYPES.read_text(
        encoding="utf-8"), re.S).group(1)
    return set(re.findall(r"^\s+(\w+)\??:", body, re.M))


@pytest.mark.skipif(not FRONT_TYPES.exists(), reason="нет фронтенда рядом")
@pytest.mark.parametrize("model, interface", [
    (Condition, "Condition"), (Interpretation, "Interpretation"), (Evidence, "Evidence"),
    (Reason, "Reason"), (SearchTrace, "SearchTrace"), (SearchTimings, "SearchTraceTimings"),
    (SearchModels, "SearchTraceModels"),
])
def test_contract_matches_frontend_types(model, interface):
    assert set(model.model_fields) == _ts_fields(interface)


def test_filter_groups_are_one_condition_and_reason_names_the_matched_group():
    out = run({"filter_alternatives": [{"genres": ["Комедии"], "origin_country": ["Франция"]},
                                       {"genres": ["Военные"]}]}, "французская комедия или военный фильм")
    assert {t.id for t in out.items} == {1, 2, 3}
    cond = out.interpretation.hard_filters[-1]
    assert (cond.id, cond.value) == ("f-alternatives", "жанр Комедии, страна Франция или жанр Военные")
    war = next(t for t in out.items if t.id == 1)
    assert war.reasons[-1].text == "Один из вариантов в каталоге: жанр Военные."


def test_namesakes_by_title_get_clarification_with_options():
    catalog = [*CATALOG, item(5, "Небо", "Сериал о курсантах лётного училища.", table="compilation", years=(2016,))]
    service = SearchService(FakeParser({"filters": {"title": "Небо"}}), Retriever(catalog))
    out = asyncio.run(service.search(InputContext(input_type="text", user_query="Найди Небо")))
    assert len(out.items) == 2 and out.clarification is not None
    assert [o.label for o in out.clarification.options] == ["Небо (фильм, 2010)", "Небо (сериал, 2016)"]
    assert out.clarification.options[1].refined_query == "Найди именно сериал «Небо» 2016 года"


def test_trace_names_parser_cache_and_retrieval_method():
    by_rating = run({"filters": {"genres": ["Комедии"]}}).trace
    assert by_rating.retrieval_method == "rating" and by_rating.parser_cached is True
    assert by_rating.models.parser == "fake" and by_rating.timings_ms.filter_ms is not None
    dumped = by_rating.model_dump()
    # Невыполненные этапы не попадают в ответ: фронт отличает «не было» от «0 мс».
    assert set(dumped["models"]) == {"parser"}
    assert not {"rank_ms", "link_ms", "whisper_ms", "vision_ms"} & set(dumped["timings_ms"])

    by_text = run({"required_semantic": ["бои на истребителях"]}).trace
    assert by_text.retrieval_method == "bm25" and by_text.timings_ms.rank_ms is not None
    assert by_text.models.embedding is None


def test_trace_names_embedding_model_when_query_is_encoded(tmp_path):
    from test_retrieval import FakeEmbedder

    service = SearchService(FakeParser({"required_semantic": ["воздушные бои"]}),
                            Retriever(CATALOG, embedder=FakeEmbedder(), index_dir=tmp_path))
    trace = asyncio.run(service.search(InputContext(input_type="text", user_query="q"))).trace
    assert trace.retrieval_method == "bm25+dense" and trace.models.embedding == "fake/bow"


def test_named_title_of_other_type_is_found_and_mismatch_is_shown():
    # «Фильм „Сеул“», а в каталоге сериал: тайтл тот же, расхождение видно, а не скрыто.
    out = run({"filters": {"title": "Сеул", "content_type": "movie"}}, "фильм Сеул")
    assert [(t.table, t.id) for t in out.items] == [("compilation", 4)]
    by_field = {r.condition_id: r for r in out.items[0].reasons}
    assert by_field["f-content_type"].status == "interpreted"
    assert by_field["f-content_type"].text == "В запросе: фильм, в каталоге: сериал."
    assert by_field["f-title"].status == "confirmed"


def test_recognized_title_is_first_candidate_even_against_filters():
    out = run({"intent": "identify", "filters": {"content_type": "compilation"},
               "required_semantic": ["лётчики"], "recognized_titles": ["«Небо»"]})
    assert (out.items[0].table, out.items[0].id) == ("movie", 1)


def test_recognized_titles_are_kept_only_for_identify():
    q, _ = normalize({"intent": "identify", "recognized_titles": ["«Декстер»", "Декстер", " "]}, load_vocab())
    assert q.recognized_titles == ["Декстер"]
    q, notes = normalize({"recognized_titles": ["Декстер"], "required_semantic": ["маньяк"]}, load_vocab())
    assert q.recognized_titles == [] and "recognized_titles без identify → убрано" in notes


def test_retrieval_candidates_carry_conditions_their_card_already_meets():
    # Выбор тайтла до конца поиска: факты — только то, что карточка уже выполняет.
    # «Сеул» найден по имени мимо фильтра «фильм»: тип у него не сошёлся, название — да.
    stages = {}
    run({"filters": {"title": "Сеул", "content_type": "movie"}}, "фильм Сеул",
        progress=lambda stage, data: stages.setdefault(stage, data))
    by_id = {c["id"]: c for c in stages["retrieval"]["candidates"]}
    assert by_id[4]["matched"] == ["f-title"]


def test_progress_skips_check_stage_without_checker():
    stages = []
    run({"filters": {"genres": ["Комедии"]}}, progress=lambda stage, data: stages.append(stage))
    assert stages == ["parse", "retrieval"]


class SlowParser(FakeParser):
    """Основной парсер, который думает дольше превью (как DeepSeek МАИ против gpt-oss)."""
    def __init__(self, data: dict, delay: float):
        super().__init__(data)
        self.delay = delay

    async def parse(self, ctx: InputContext) -> ParseResult:
        await asyncio.sleep(self.delay)
        return await super().parse(ctx)


class BrokenParser:
    async def parse(self, ctx: InputContext) -> ParseResult:
        raise RuntimeError("429")


def run_with_preview(main, preview):
    stages = []
    service = SearchService(main, Retriever(CATALOG), preview_parser=preview)
    out = asyncio.run(service.search(InputContext(input_type="text", user_query="запрос"),
                                     progress=lambda stage, data: stages.append((stage, data))))
    return out, stages


def test_preview_shows_candidates_before_main_parse():
    out, stages = run_with_preview(SlowParser({"filters": {"genres": ["Комедии"]}}, 0.2),
                                   FakeParser({"filters": {"origin_country": ["Франция"]}}))
    assert [s for s, _ in stages] == ["preview", "parse", "retrieval"]
    preview = stages[0][1]
    assert preview["parser"] == "fake" and {c["id"] for c in preview["candidates"]} == {2, 3}
    assert set(preview["candidates"][0]) == {"table", "id", "title", "years", "poster"}
    # выдача — по основному разбору, превью в неё не попадает
    assert {t.id for t in out.items} == {2, 3}
    assert {c["id"] for c in stages[2][1]["candidates"]} == {2, 3}


def test_preview_skipped_when_late_or_broken():
    _, stages = run_with_preview(FakeParser({"filters": {"genres": ["Комедии"]}}),
                                 SlowParser({"filters": {"genres": ["Военные"]}}, 0.2))
    assert [s for s, _ in stages] == ["parse", "retrieval"]
    out, stages = run_with_preview(SlowParser({"filters": {"genres": ["Комедии"]}}, 0.05), BrokenParser())
    assert [s for s, _ in stages] == ["parse", "retrieval"] and out.items
