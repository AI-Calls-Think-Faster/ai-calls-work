"""Внешние тексты и факты карточки (ivi_ml/enrichment.py): склейка, поиск, проверка, источник цитаты."""
import asyncio

import pytest

pytest.importorskip("snowballstemmer")

from ivi_ml.contracts import InputContext  # noqa: E402
from ivi_ml.enrichment import (  # noqa: E402
    attach_enrichment, evidence_body, fact_lines, locate_quote, search_extra,
)
from ivi_ml.evidence import CheckCondition, EvidenceChecker, card_text, parse_checks  # noqa: E402
from ivi_ml.retrieval import Retriever  # noqa: E402
from ivi_ml.search import SearchService  # noqa: E402
from test_evidence import FakeLLM  # noqa: E402
from test_search import CATALOG, FakeParser, item  # noqa: E402

WIKI = "https://ru.wikipedia.org/wiki/Декстер"
WD = "https://www.wikidata.org/wiki/Q1"
PLOT = ("Днём Декстер Морган работает криминалистом полиции Майами. "
        "Сержант Доакс подозревает его и устраивает слежку. "
        "Ночью Декстер выслеживает убийц, ушедших от правосудия.")
SPOILER = "В финале Декстер инсценирует свою гибель в урагане."

FRAGMENTS = [
    {"table": "compilation", "id": 9, "kind": "description", "part_key": "elisey", "body": "Описание Иви — уже в карточке"},
    {"table": "compilation", "id": 9, "kind": "plot", "part_key": "ruwiki", "body": PLOT, "source_url": WIKI},
    {"table": "compilation", "id": 9, "kind": "plot", "part_key": "ruwiki", "body": "Повтор того же ключа"},
    {"table": "compilation", "id": 9, "kind": "plot", "part_key": "enwiki", "body": "Dexter Morgan is a blood spatter analyst.",
     "source_url": "https://en.wikipedia.org/wiki/Dexter"},
    {"table": "compilation", "id": 9, "kind": "trivia_spoiler", "part_key": "kinopoisk_dev:3", "body": SPOILER,
     "source_url": "https://www.kinopoisk.ru/series/1/"},
]
FACTS = [
    {"table": "compilation", "id": 9, "feature": "narrative_location", "value": "Майами", "evidence": "P840", "source_url": WD},
    {"table": "compilation", "id": 9, "feature": "narrative_location", "value": "майами", "evidence": "P840", "source_url": WD},
    {"table": "compilation", "id": 9, "feature": "character", "value": "Джеймс Доакс", "actor": "Эрик Кинг",
     "evidence": "P161 / P453", "source_url": WD},
    {"table": "compilation", "id": 9, "feature": "actor", "value": "Майкл С. Холл", "evidence": "persons",
     "source_url": "https://www.kinopoisk.ru/series/1/"},
    {"table": "compilation", "id": 9, "feature": "color_palette", "value": "dark", "evidence": "постер"},
    {"table": "compilation", "id": 9, "feature": "color_palette", "value": "warm", "evidence": "кадры фильма: 12"},
]


def dexter(**kw):
    base = item(9, "Декстер", "Криминалист полиции ведёт двойную жизнь.", table="compilation",
                years=(2006, 2013), genres=("Триллеры",), country="США")
    return attach_enrichment([base], FRAGMENTS, FACTS)[0] if not kw.get("bare") else base


def test_attach_skips_ivi_description_and_collapses_repeats():
    it = dexter()
    assert [(f.kind, f.part_key, f.lang) for f in it.fragments] == [
        ("plot", "ruwiki", "ru"), ("plot", "enwiki", "en"), ("trivia_spoiler", "kinopoisk_dev:3", "ru")]
    assert it.fragments[0].body == PLOT  # первый текст по ключу, повтор отброшен
    assert [f.value for f in it.features if f.feature == "narrative_location"] == ["Майами"]


def test_items_without_enrichment_are_untouched():
    plain = CATALOG[0]
    assert attach_enrichment([plain], FRAGMENTS, FACTS)[0] is plain
    assert search_extra(plain) == ""
    assert Retriever(CATALOG).bm25_extra is None  # без обогащения второго поля нет


def test_main_field_is_unchanged_extra_field_has_facts_and_russian_texts_but_not_english():
    assert dexter().search_text() == dexter(bare=True).search_text()
    text = search_extra(dexter())
    assert "Майами" in text and "Джеймс Доакс" in text and "Сержант Доакс" in text
    assert "blood spatter" not in text
    assert SPOILER in text  # спойлер ищется, но не цитируется (см. ниже)


def test_search_extra_respects_length_limit():
    extra = search_extra(dexter(), max_chars=40)
    assert len(extra) <= len("Майами Джеймс Доакс Майкл С. Холл") + 1 + 40


def test_bm25_finds_title_by_detail_only_in_enrichment():
    import numpy as np
    pool = np.ones(len(CATALOG) + 1, dtype=bool)
    plain = Retriever([*CATALOG, dexter(bare=True)]).bm25_scores("сержант Доакс следит", pool.copy())
    enriched = Retriever([*CATALOG, dexter()]).bm25_scores("сержант Доакс следит", pool.copy())
    assert plain.max() == 0 and enriched[-1] > 0 and enriched[:-1].max() == 0
    off = Retriever([*CATALOG, dexter()], extra_weight=0).bm25_scores("сержант Доакс следит", pool.copy())
    assert off.max() == 0


def test_with_chunk_index_bm25_reads_ivi_description_only_by_default():
    import numpy as np
    from ivi_ml.retrieval import ChunkIndex
    catalog = [*CATALOG, dexter()]
    chunks = ChunkIndex(np.eye(len(catalog), dtype=np.float32), np.arange(len(catalog)))
    f2 = Retriever(catalog, chunks=chunks)  # схема F2: внешние тексты ищут векторы чанков
    assert f2.extra_weight == 0 and f2.bm25_extra is None
    assert Retriever(catalog).extra_weight == 0.5  # без векторов второе поле нужно BM25
    assert Retriever(catalog, chunks=chunks, extra_weight=0.5).bm25_extra is not None  # F3 — настройкой


def test_card_has_facts_and_nearest_plot_but_no_spoiler_and_poster_color():
    it = dexter()
    card = card_text(it, "за героем следит сержант")
    assert "- Место действия (Wikidata): Майами" in card
    assert "Персонажи (Wikidata): Джеймс Доакс (Эрик Кинг)" in card
    assert "Гамма кадров (Справочные данные): тёплая" in card and "тёмная" not in card
    assert "Сюжет (Википедия: сюжет): " in card and "Сержант Доакс подозревает его" in card
    assert SPOILER not in card and "blood spatter" not in card


def test_without_overlap_card_shows_beginning_of_plot():
    body = evidence_body(dexter(), "космические корабли")
    assert "Сюжет (Википедия: сюжет): Днём Декстер Морган" in body


def test_quote_from_fact_line_and_plot_is_accepted_spoiler_is_not():
    it = dexter()
    conds = [CheckCondition("s-1", "require", "действие в Майами"),
             CheckCondition("s-2", "require", "за героем следит полицейский"),
             CheckCondition("s-3", "require", "герой инсценирует гибель")]
    data = {"results": [{"key": it.key, "checks": [
        {"condition_id": "s-1", "verdict": "yes", "quote": "Место действия (Wikidata): Майами"},
        {"condition_id": "s-2", "verdict": "yes", "quote": "Сержант Доакс подозревает его и устраивает слежку"},
        {"condition_id": "s-3", "verdict": "yes", "quote": "Декстер инсценирует свою гибель в урагане"}]}]}
    verdicts, downgraded = parse_checks(data, conds, [it])
    got = {cid: c.verdict for cid, c in verdicts[it.key].items()}
    assert got == {"s-1": "yes", "s-2": "yes", "s-3": "unknown"} and downgraded == 1


def test_locate_quote_names_source():
    it = dexter()
    assert locate_quote(it, "Сержант Доакс подозревает его") == ("Википедия: сюжет", WIKI)
    assert locate_quote(it, "Место действия (Wikidata): Майами") == ("Wikidata: место действия", WD)
    assert locate_quote(it, "Криминалист полиции ведёт двойную жизнь") is None
    assert locate_quote(it, SPOILER) is None


def test_fact_lines_empty_without_features():
    assert fact_lines(CATALOG[0]) == []


def run(catalog, data, llm):
    service = SearchService(FakeParser(data), Retriever(catalog), checker=EvidenceChecker(llm, batch_size=2))
    return asyncio.run(service.search(InputContext(input_type="text", user_query="q")))


def test_confirmed_reason_cites_external_source():
    catalog = [*CATALOG, dexter()]
    llm = FakeLLM({("compilation:9", "s-1"): ("yes", "Сержант Доакс подозревает его и устраивает слежку")})
    out = run(catalog, {"required_semantic": ["сержант следит за героем"]}, llm)
    top = out.items[0]
    assert (top.table, top.id) == ("compilation", 9)
    reason = next(r for r in top.reasons if r.status == "confirmed")
    ev = reason.evidence[0]
    assert (ev.source, ev.title, ev.url) == ("enrichment", "Википедия: сюжет", WIKI)
    assert reason.text == "Совпадение — Википедия: сюжет:"


def test_quote_from_ivi_description_stays_catalog_evidence():
    catalog = [*CATALOG, dexter()]
    llm = FakeLLM({("compilation:9", "s-1"): ("yes", "Криминалист полиции ведёт двойную жизнь")})
    out = run(catalog, {"required_semantic": ["двойная жизнь криминалиста"]}, llm)
    reason = next(r for r in out.items[0].reasons if r.status == "confirmed")
    assert reason.evidence[0].source == "catalog" and reason.text == "Совпадение в описании Иви:"


def test_missing_text_mentions_external_data_when_title_has_it():
    catalog = [*CATALOG, dexter()]
    out = run(catalog, {"required_semantic": ["сержант следит за героем"]}, FakeLLM())
    u = next(u for u in out.unverified_items if u.id == 9)
    assert u.missing == ["«сержант следит за героем» — в описании Иви и справочных данных об этом ничего нет"]


def test_long_plot_keeps_matching_sentences_and_marks_gaps():
    filler = " ".join(f"Эпизод {n} без связи с запросом." for n in range(60))
    long_plot = {**FRAGMENTS[1], "body": f"{filler} Сержант Доакс подозревает его. Он устраивает слежку. {filler}"}
    it = attach_enrichment([dexter(bare=True)], [long_plot])[0]
    body = evidence_body(it, "сержант Доакс устраивает слежку")
    assert "Сержант Доакс подозревает его. Он устраивает слежку." in body  # соседние — без « … »
    assert " … " in body and len(body) < 1600
