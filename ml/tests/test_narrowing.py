"""Сужение кандидатов вопросами при поиске конкретного тайтла: признаки, выбор вопроса, встраивание в поиск."""
import asyncio
from dataclasses import replace

import pytest
from pydantic import ValidationError

pytest.importorskip("snowballstemmer")

from ivi_ml.contracts import InputContext, NarrowingAnswer  # noqa: E402
from ivi_ml.evidence import EvidenceChecker  # noqa: E402
from ivi_ml.narrowing import (  # noqa: E402
    MAX_CUTS, NARROW_POOL, keeps, narrow, narrowing_clarification, needs_narrowing, next_question,
)
from ivi_ml.retrieval import Hit, Retrieval  # noqa: E402
from ivi_ml.search import SearchService  # noqa: E402
from test_evidence import FakeLLM  # noqa: E402
from test_search import FakeParser, item  # noqa: E402


def ans(feature, value=""):
    return NarrowingAnswer(feature=feature, value=value)


# 20 тайтлов: нечётные — сериалы, 1–10 — российские, годы 1992…2030 через два, жанры через один.
POOL = [item(i, f"Тайтл {i}", f"Герой {i} ищет клад.", table="compilation" if i % 2 else "movie",
             years=(1990 + 2 * i,), genres=("Комедии",) if i % 2 else ("Детективы",),
             country="Россия" if i <= 10 else "США") for i in range(1, 21)]


def hits(items, lead=(5, 5)):
    """Кандидаты по порядку; у лидера — места в списках BM25 и векторов."""
    return [Hit(it, 1 / (n + 1), {"bm25": lead[0], "dense": lead[1]} if n == 0 else {"bm25": n + 1, "dense": n + 1})
            for n, it in enumerate(items)]


def retrieval(items=POOL, lead=(5, 5), method="bm25+dense", recognized=()):
    return Retrieval(hits(items, lead), {"method": method, "recognized": list(recognized),
                                         "candidates_after_filter": len(items)})


# --- контракт и признаки -------------------------------------------------------------------

@pytest.mark.parametrize("feature, value", [
    ("type", "serial"), ("era", "before:90"), ("era", "after:1990"), ("country", "usa"),
    ("genre", "yes"), ("genre", "maybe:Комедии"), ("stop", "x"),
])
def test_answer_rejects_unknown_values(feature, value):
    with pytest.raises(ValidationError):
        ans(feature, value)


def test_skip_and_stop_do_not_cut():
    assert not ans("type", "skip").cuts and not ans("genre", "skip:Комедии").cuts and not ans("stop").cuts
    assert ans("era", "since:2010").cuts and ans("genre", "no:Комедии").cuts


def test_era_keeps_titles_near_the_border_on_both_sides():
    near = item(1, "Т", "с", years=(2019,))
    assert keeps(near, ans("era", "since:2020")) and keeps(near, ans("era", "before:2020"))
    assert not keeps(item(2, "Т", "с", years=(2010,)), ans("era", "since:2020"))
    # Сериал идёт годами: «после 2015» — по последнему сезону, «до 2015» — по первому.
    serial = item(3, "Т", "с", table="compilation", years=(2008, 2009, 2016))
    assert keeps(serial, ans("era", "since:2015")) and keeps(serial, ans("era", "before:2015"))


def test_missing_feature_never_cuts():
    blank = item(1, "Т", "с", years=(), genres=(), country=None)
    for a in (ans("era", "before:1980"), ans("country", "foreign"), ans("genre", "yes:Ужасы")):
        assert keeps(blank, a)
    assert keeps(item(2, "Т", "с", country="Unknown"), ans("country", "ru"))
    # Совместное производство — и российский, и зарубежный.
    both = replace(item(3, "Т", "с", country=None), countries=("Россия", "Франция"))
    assert keeps(both, ans("country", "ru")) and keeps(both, ans("country", "foreign"))


def test_question_splits_pool_and_skip_drops_the_feature():
    items = [h.item for h in hits(POOL)]
    first = next_question(items, [])
    assert first is not None and first.key == "type"  # тип, комедия/детектив и страна делят пополам; тип — дешевле
    after = next_question(items, [ans("type", "skip")])
    assert after.key != "type"
    # «Не помню» про год снимает все границы, а не только спрошенную.
    no_era = next_question(items, [ans("type", "skip"), ans("era", "skip"), ans("country", "skip")])
    assert no_era is None or not no_era.key.startswith("era")


def test_question_that_does_not_split_is_not_asked():
    same = [item(i, "Т", "с", table="compilation", years=(2010,), genres=("Комедии",)) for i in range(10)]
    assert next_question(same, []) is None


# --- триггер ------------------------------------------------------------------------------

def test_trigger_only_for_unsure_leader_of_hybrid_retrieval():
    assert needs_narrowing(retrieval(lead=(5, 5)), 8)
    assert not needs_narrowing(retrieval(lead=(1, 2)), 8)  # лидер в топ-2 у обоих списков
    assert needs_narrowing(retrieval(lead=(1, 3)), 8)
    assert not needs_narrowing(retrieval(method="bm25"), 8)  # без векторов признака уверенности нет
    assert not needs_narrowing(retrieval(recognized=["compilation:1"]), 8)  # парсер узнал тайтл
    assert not needs_narrowing(retrieval(POOL[:8]), 8)  # и так всё уходит на проверку


# --- сужение ------------------------------------------------------------------------------

def test_narrow_cuts_in_order_and_labels_answers_on_server():
    forged = NarrowingAnswer(feature="type", value="compilation", label="<b>чужая подпись</b>")
    n = narrow(hits(POOL), [forged, ans("country", "ru")], 8)
    assert [h.item.id for h in n.hits] == [1, 3, 5, 7, 9]
    assert n.state.pool == 20 and n.state.remaining == 5
    assert [a.label for a in n.state.answers] == ["Сериал", "Российский или советский"]
    assert n.question is None  # осталось не больше k_check


def test_narrow_stops_on_stop_and_after_max_cuts():
    assert narrow(hits(POOL), [ans("stop")], 8).question is None
    assert narrow(hits(POOL), [], 8).question is not None
    many = [item(i, "Т", "с", table="compilation" if i % 2 else "movie", years=(1960 + i,),
                 genres=("Комедии", "Ужасы") if i % 3 else ("Детективы",), country="Россия" if i % 4 else "США")
            for i in range(NARROW_POOL)]
    cuts = [ans("genre", "skip:Комедии"), ans("type", "compilation"), ans("genre", "no:Ужасы"),
            ans("era", "since:1970")][:MAX_CUTS + 1]
    n = narrow(hits(many), cuts, 2)
    assert sum(a.cuts for a in n.state.answers) == MAX_CUTS and n.question is None


def test_pool_is_capped():
    big = [item(i, "Т", "с", table="compilation" if i % 2 else "movie") for i in range(NARROW_POOL + 15)]
    assert narrow(hits(big), [], 8).state.pool == NARROW_POOL


def test_clarification_carries_answers_not_text():
    n = narrow(hits(POOL), [], 8)
    c = narrowing_clarification(n.question, n.state)
    assert c.question.endswith("Кандидатов: 20.")
    assert [o.label for o in c.options] == ["Фильм", "Сериал", "Не помню", "Хватит, покажите, что есть"]
    assert all(o.refined_query is None and o.narrowing is not None for o in c.options)
    assert [o.id for o in c.options] == ["narrow:type:movie", "narrow:type:compilation", "narrow:type:skip", "narrow:stop:"]


# --- в сервисе поиска -----------------------------------------------------------------------

class FakeRetriever:
    """Отдаёт кандидатов в заданном порядке; запоминает, какую глубину отбора просили."""

    dense_index = "on"

    def __init__(self, items, lead=(5, 5)):
        self.items, self.lead, self.depths = items, lead, []

    def search(self, q, k, method, **kw):
        self.depths.append(k)
        return Retrieval(hits(self.items, self.lead)[:k], {"method": "bm25+dense", "candidates_after_filter": len(self.items)})


IDENTIFY = {"intent": "identify", "required_semantic": ["герой ищет клад"]}


def search(answers, *, lead=(5, 5), table=None, data=IDENTIFY):
    llm = FakeLLM(table)
    retriever = FakeRetriever(POOL, lead)
    service = SearchService(FakeParser(data), retriever, checker=EvidenceChecker(llm))
    out = asyncio.run(service.search(InputContext(input_type="text", user_query="герой ищет клад"),
                                     narrowing=answers))
    return out, retriever, llm


def test_unsure_identify_asks_instead_of_checking_top8():
    out, retriever, llm = search([])
    assert retriever.depths == [NARROW_POOL]
    assert llm.calls == []  # проверку не тратим, пока задаём вопрос
    assert out.items == [] and out.unverified_items == [] and out.empty_reason is None
    assert out.clarification.options[0].narrowing == ans("type", "movie")
    assert out.narrowing.pool == 20 and out.narrowing.remaining == 20


def test_answers_narrow_the_pool_and_check_only_what_is_left():
    quote = "Герой 7 ищет клад."
    out, _, llm = search([ans("type", "compilation"), ans("country", "ru")],
                         table={("compilation:7", "s-1"): ("yes", quote)})
    assert [k for batch in llm.calls for k in batch] == [f"compilation:{i}" for i in (1, 3, 5, 7, 9)]
    assert [(t.table, t.id) for t in out.items] == [("compilation", 7)]
    assert out.clarification is None
    assert out.narrowing.remaining == 5
    assert any("сериал, российский или советский" in a and "из 20" in a for a in out.interpretation.assumptions)


def test_no_guiding_question_after_narrowing_answers():
    out, _, _ = search([ans("type", "compilation"), ans("country", "ru")])  # всё unknown
    assert out.items == [] and out.unverified_items and out.clarification is None


def test_answers_reuse_the_pool_instead_of_searching_the_catalog_again():
    retriever = FakeRetriever(POOL, (5, 5))
    plain = retriever.search
    retriever.search = lambda *a, **kw: replace(
        r := plain(*a, **kw), trace={**r.trace, "semantic_calls": 1, "embedding_model": "bge-m3"})
    service = SearchService(FakeParser(IDENTIFY), retriever, checker=EvidenceChecker(FakeLLM(None)),
                            preview_parser=FakeParser(IDENTIFY))
    previews = []  # черновой разбор: на шаге сужения кандидаты — пул, превью их только перепутало бы
    service._preview = lambda *a: previews.append(1) or asyncio.sleep(0)
    ctx = InputContext(input_type="text", user_query="герой ищет клад")
    steps = ([], [ans("type", "compilation")], [ans("type", "compilation"), ans("country", "ru")])
    outs = [asyncio.run(service.search(ctx, narrowing=list(a), progress=lambda *_: None)) for a in steps]
    assert retriever.depths == [NARROW_POOL]  # каталог прошли один раз — на первом шаге
    assert previews == [1]
    assert [o.narrowing.remaining for o in outs] == [20, 10, 5]
    assert outs[0].trace.models.embedding == "bge-m3"  # запрос кодировали только на первом шаге
    assert outs[1].trace.models.embedding is None and outs[1].trace.retrieval_method == "bm25+dense"
    # Новый поиск с нуля и другой разбор — снова отбор по каталогу.
    asyncio.run(service.search(ctx, narrowing=[]))
    service.parser = FakeParser({**IDENTIFY, "required_semantic": ["другое"]})
    asyncio.run(service.search(ctx, narrowing=[ans("type", "compilation")]))
    assert retriever.depths == [NARROW_POOL] * 3


def test_answers_that_cut_everything_explain_it():
    out, _, llm = search([ans("type", "movie"), ans("genre", "yes:Комедии")])
    assert llm.calls == [] and out.items == [] and out.narrowing.remaining == 0
    assert out.empty_reason.startswith("Под ваши ответы не подошёл ни один из 20")


def test_confident_leader_and_media_search_check_top8_as_before():
    out, retriever, llm = search([], lead=(1, 1))
    assert retriever.depths == [NARROW_POOL] and out.narrowing is None
    assert sum(len(batch) for batch in llm.calls) == 8
    # Прежний наводящий вопрос с новым текстом запроса — сужения не было.
    assert all(o.narrowing is None and o.refined_query for o in out.clarification.options)
    out, retriever, _ = search(None)  # медиа: клиент сужение не поддерживает
    assert retriever.depths == [8] and out.narrowing is None


def test_recommend_is_never_narrowed():
    out, retriever, _ = search([], data={"required_semantic": ["герой ищет клад"]})
    assert retriever.depths == [8] and out.narrowing is None


def test_narrowing_replaces_parser_question_for_vague_retelling():
    # Прод 06.12: «отец один растит пятерых дочерей» — парсер просит вспомнить деталь, отбор не уверен.
    vague = {**IDENTIFY, "clarification": "Вспомните ещё какую-нибудь деталь?"}
    out, retriever, llm = search([], data=vague)
    assert retriever.depths == [NARROW_POOL] and llm.calls == []
    assert out.clarification.options[0].narrowing is not None and out.clarification.allow_free_text
    assert out.items == [] and out.unverified_items == []
    # После ответов общий вопрос парсера не повторяем.
    out, _, _ = search([ans("type", "compilation"), ans("country", "ru")], data=vague)
    assert out.clarification is None and out.narrowing.remaining == 5
    # Лидер уверен — сужения нет, вопрос парсера остаётся.
    out, _, _ = search([], lead=(1, 1), data=vague)
    assert out.narrowing is None and out.clarification.question == "Вспомните ещё какую-нибудь деталь?"
