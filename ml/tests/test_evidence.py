"""Проверка условий по карточке: цитаты, решение по тайтлу и встраивание в поиск (LLM подменена)."""
import asyncio
import json
import re

import pytest

pytest.importorskip("snowballstemmer")

from ivi_ml.contracts import InputContext  # noqa: E402
from ivi_ml.evidence import (  # noqa: E402
    Check, CheckCondition, EvidenceChecker, card_text, decide, parse_checks, quote_in_card,
)
from ivi_ml.llm import LLMResult, LLMUnavailable  # noqa: E402
from ivi_ml.retrieval import Retriever  # noqa: E402
from ivi_ml.search import (  # noqa: E402
    CHECK_FAILED_ASSUMPTION, CHECKED_ASSUMPTION, EXCLUSIONS_ASSUMPTION, SearchService,
)
from test_search import CATALOG, FakeParser, item  # noqa: E402

PILOT = "Лётчики-истребители ведут воздушные бои над морем."


class FakeLLM:
    """Отвечает по таблице (ключ, id условия) → (вердикт, цитата); остальное — unknown."""

    def __init__(self, table=None, fail=False):
        self.table, self.fail, self.calls = table or {}, fail, []

    async def complete_json(self, messages, *, schema, schema_name, max_tokens, validate):
        user = messages[-1]["content"]
        keys = re.findall(r"^\[((?:movie|compilation):\d+)\]$", user, re.M)
        ids = [c["id"] for c in json.loads(user.split("\n\n", 1)[0].removeprefix("Условия:\n"))]
        self.calls.append(keys)
        if self.fail:
            raise LLMUnavailable({"fake": "429"})
        data = {"results": [
            {"key": k, "checks": [
                {"condition_id": cid, "verdict": self.table.get((k, cid), ("unknown", None))[0],
                 "quote": self.table.get((k, cid), ("unknown", None))[1]} for cid in ids]}
            for k in keys]}
        validate(data)
        return LLMResult(data=data, model="fake", cached=False, usage={"total_tokens": 100})


def run(data, llm, **kw):
    service = SearchService(FakeParser(data), Retriever(CATALOG), checker=EvidenceChecker(llm, batch_size=2))
    return asyncio.run(service.search(InputContext(input_type="text", user_query="q"), **kw))


def test_country_line_does_not_confirm_plot_setting():
    conds = [CheckCondition("s-1", "require", "действие во Франции")]
    data = {"results": [{"key": "movie:3", "checks": [
        {"condition_id": "s-1", "verdict": "yes", "quote": "Страна: Франция"}]}]}
    verdicts, downgraded = parse_checks(data, conds, [CATALOG[2]])
    assert downgraded == 1 and verdicts["movie:3"]["s-1"].verdict == "unknown"


def test_quote_must_be_verbatim_up_to_case_yo_quotes_and_ellipsis():
    card = card_text(CATALOG[0])
    assert quote_in_card("летчики-истребители ведут воздушные бои", card)
    assert quote_in_card("«История военного лётчика» … бои над морем", card)
    assert not quote_in_card("лётчики сбивают вражеские самолёты", card)
    assert not quote_in_card("бои", card)  # слишком короткая — не доказательство
    assert quote_in_card("Страна: Россия", card)


def test_yes_without_card_quote_is_downgraded_and_missing_condition_is_unknown():
    conds = [CheckCondition("s-1", "require", "бои"), CheckCondition("s-2", "require", "море")]
    data = {"results": [{"key": "movie:1", "checks": [
        {"condition_id": "s-1", "verdict": "yes", "quote": "сбивают вражеские самолёты над океаном"}]}]}
    verdicts, downgraded = parse_checks(data, conds, [CATALOG[0]])
    assert downgraded == 1
    assert verdicts["movie:1"]["s-1"] == Check("s-1", "unknown", "сбивают вражеские самолёты над океаном", True)
    assert verdicts["movie:1"]["s-2"].verdict == "unknown"


@pytest.mark.parametrize("verdicts, expected", [
    ({"s-1": "yes", "x-1": "unknown"}, "unmentioned"),
    ({"s-1": "yes"}, "unmentioned"),
    ({"s-1": "yes", "x-1": ("no", "насилия нет")}, "confirmed"),
    ({"s-1": "yes", "x-1": "no"}, "unmentioned"),  # «нет» без цитаты — не доказательство отсутствия
    ({"s-1": "yes", "x-1": "yes"}, "rejected"),
    ({"s-1": "no", "x-1": "no"}, "rejected"),
    ({"s-1": "unknown", "x-1": "no"}, "unverified"),
    ({"s-1": "unknown", "x-1": "yes"}, "rejected"),
])
def test_decide(verdicts, expected):
    conds = [CheckCondition("s-1", "require", "a"), CheckCondition("x-1", "exclude", "b")]
    checks = {k: Check(k, *v) if isinstance(v, tuple) else Check(k, v) for k, v in verdicts.items()}
    assert decide(checks, conds) == expected


def test_search_splits_confirmed_unverified_and_drops_contradicted():
    llm = FakeLLM({("movie:1", "s-1"): ("yes", "ведут воздушные бои над морем"),
                   ("movie:2", "s-1"): ("no", None)})
    out = run({"required_semantic": ["история про лётчиков"]}, llm)
    assert [(t.id, t.rank) for t in out.items] == [(1, 1)]
    top = out.items[0]
    assert top.reason == "ведут воздушные бои над морем"
    assert top.reasons[0].status == "confirmed" and top.reasons[0].evidence[0].quote == top.reason
    assert [(u.table, u.id) for u in out.unverified_items] == [("compilation", 4)]
    assert out.unverified_items[0].missing == ["«история про лётчиков» — в описании Иви об этом ничего нет"]
    assert out.interpretation.assumptions == [CHECKED_ASSUMPTION]
    assert out.debug["evidence"]["rejected"] == 1 and out.debug["evidence"]["calls"] == 2
    assert out.trace.semantic_calls == 2
    assert out.trace.models.checker == "fake"


def test_nothing_confirmed_gives_honest_empty_answer():
    llm = FakeLLM({(f"{it.table}:{it.id}", "s-1"): ("no", None) for it in CATALOG})
    out = run({"required_semantic": ["истории про шахматы"]}, llm)
    assert out.items == [] and out.unverified_items == []
    assert out.empty_reason == (
        "Проверено 3 ближайших по описанию тайтлов: описание Иви ни у одного не подтверждает «истории про шахматы».")


def test_exclusion_found_in_card_drops_title():
    llm = FakeLLM({("movie:1", "s-1"): ("yes", PILOT), ("movie:1", "x-1"): ("yes", "военного лётчика")})
    out = run({"required_semantic": ["бои"], "excluded_semantic": ["военные"]}, llm)
    assert all(t.id != 1 for t in [*out.items, *out.unverified_items])


@pytest.mark.parametrize("quote", [None, "Страна: Россия", "Сцен насилия нет"])
def test_exclusion_no_requires_a_quote_from_synopsis(quote):
    conditions = [CheckCondition("x-1", "exclude", "сцены насилия")]
    data = {"results": [{"key": "movie:1", "checks": [
        {"condition_id": "x-1", "verdict": "no", "quote": quote}]}]}
    verdicts, downgraded = parse_checks(data, conditions, [CATALOG[0]])
    assert downgraded == 1 and verdicts["movie:1"]["x-1"].verdict == "unknown"


@pytest.mark.parametrize("term, present, absent", [
    ("насилие", "В сюжете есть сцены насилия.", "Сцен насилия нет."),
    ("гибель животных", "В сюжете показана гибель животных.", "Гибели животных нет."),
    ("прыжки с высоты", "В сюжете показаны прыжки с высоты.", "Прыжков с высоты нет."),
    ("автомобильные аварии", "В сюжете показаны автомобильные аварии.", "Автомобильных аварий нет."),
    ("сцены пожара", "В сюжете показаны сцены пожара.", "Сцен пожара нет."),
])
def test_search_strict_semantic_exclusion_handles_presence_absence_and_silence(term, present, absent):
    theme = "Семья отправляется в поездку."
    # Порядок отбора: молчащая карточка первой — в выдаче она всё равно ниже подтверждённой.
    catalog = [item(i, f"История {i}", f"{theme} {text}") for i, text in enumerate(("", present, absent), 1)]
    evidence = {(f"movie:{i}", "s-1"): ("yes", theme) for i in range(1, 4)}
    evidence.update({("movie:2", "x-1"): ("yes", present), ("movie:3", "x-1"): ("no", absent)})
    llm = FakeLLM(evidence)
    service = SearchService(FakeParser({"required_semantic": [theme], "excluded_semantic": [term]}),
                            Retriever(catalog), checker=EvidenceChecker(llm))
    out = asyncio.run(service.search(InputContext(input_type="text", user_query=f"{theme} Без {term}")))

    assert {key for batch in llm.calls for key in batch} == {"movie:1", "movie:2", "movie:3"}
    assert [(it.id, it.rank) for it in out.items] == [(3, 1), (1, 2)]  # упомянувшая тему (2) отброшена
    assert out.unverified_items == []
    confirmed, silent = (next(r for r in it.reasons if r.condition_id == "x-1") for it in out.items)
    assert confirmed.status == "confirmed" and confirmed.evidence[0].quote == absent
    assert silent.status == "interpreted" and silent.evidence == []
    assert silent.text == f"Описание Иви не упоминает «{term}»."
    assert out.interpretation.assumptions == [CHECKED_ASSUMPTION, EXCLUSIONS_ASSUMPTION]
    assert out.debug["evidence"]["rejected"] == 1


def test_exclusion_mentioned_everywhere_gives_honest_empty_answer():
    scene = "Герои попадают в сцены насилия"
    catalog = [item(i, f"История {i}", f"{scene}, часть {i}.") for i in range(1, 4)]
    llm = FakeLLM({(f"movie:{i}", "x-1"): ("yes", scene) for i in range(1, 4)})
    service = SearchService(FakeParser({"excluded_semantic": ["насилие"]}), Retriever(catalog),
                            checker=EvidenceChecker(llm))
    out = asyncio.run(service.search(InputContext(input_type="text", user_query="Без насилия")))
    assert out.items == [] and out.unverified_items == []
    assert out.empty_reason == "Проверено 3 ближайших по описанию тайтлов: описание Иви у каждого упоминает исключённое «насилие»."


def test_disabled_checker_does_not_put_unchecked_exclusions_in_main_results():
    service = SearchService(FakeParser({"excluded_semantic": ["насилие"]}), Retriever(CATALOG))
    out = asyncio.run(service.search(InputContext(input_type="text", user_query="Только без насилия")))
    assert not out.items and out.unverified_items
    assert out.empty_reason.startswith("Проверка условий по описанию сейчас недоступна")
    assert any("насилие" in reason for reason in out.unverified_items[0].missing)


def test_llm_down_moves_candidates_to_unverified_not_to_top():
    out = run({"required_semantic": ["история про лётчиков"]}, FakeLLM(fail=True))
    assert out.items == []
    assert out.unverified_items and out.unverified_items[0].id == 1
    assert out.unverified_items[0].reasons[0].status == "interpreted"
    assert out.unverified_items[0].missing == ["«история про лётчиков» — проверка по описанию сейчас недоступна"]
    assert CHECK_FAILED_ASSUMPTION in out.interpretation.assumptions
    assert out.empty_reason.startswith("Проверка условий по описанию сейчас недоступна")
    assert out.debug["evidence"]["failed_batches"] == 2 and out.debug["evidence"]["unchecked"] == 3
    assert out.trace.models.checker is None  # ни одна пачка не ответила


def test_filters_only_query_is_not_checked():
    llm = FakeLLM()
    out = run({"filters": {"origin_country": ["Франция"]}}, llm)
    assert llm.calls == [] and out.debug["evidence"] is None and len(out.items) == 2


def test_candidates_go_in_batches():
    llm = FakeLLM()
    asyncio.run(EvidenceChecker(llm, batch_size=3).check([CheckCondition("s-1", "require", "a")], CATALOG))
    assert [len(c) for c in llm.calls] == [3, 1]


def test_card_text_has_meta_and_synopsis():
    text = card_text(item(5, "Тест", "Сюжет.", table="compilation", years=(2016, 2018)))
    assert text.splitlines() == ["Название: Тест", "Тип: сериал", "Годы: 2016–2018", "Жанры: Драмы",
                                 "Страна: Россия", "Описание: Сюжет."]


def test_unconfirmed_condition_is_only_in_missing_not_repeated_in_reasons():
    llm = FakeLLM({("movie:1", "s-1"): ("yes", "ведут воздушные бои над морем")})
    out = run({"required_semantic": ["история про лётчиков"]}, llm)
    (reason,) = out.items[0].reasons
    assert reason.text == "Совпадение в описании Иви:" and reason.evidence[0].quote == "ведут воздушные бои над морем"
    assert out.unverified_items
    for u in out.unverified_items:
        assert u.missing == ["«история про лётчиков» — в описании Иви об этом ничего нет"]
        assert all(r.condition_id != "s-1" for r in u.reasons)


IDENTIFY = {"intent": "identify", "required_semantic": ["история"]}


def test_identify_single_confirmed_title_is_the_answer():
    llm = FakeLLM({("movie:1", "s-1"): ("yes", "История военного лётчика")})
    out = run(IDENTIFY, llm)
    assert [t.id for t in out.items] == [1] and out.clarification is None


def test_identify_several_confirmed_titles_asks_which_one():
    llm = FakeLLM({("movie:1", "s-1"): ("yes", "История военного лётчика"),
                   ("movie:2", "s-1"): ("yes", "попадают в нелепые истории")})
    out = run(IDENTIFY, llm)
    assert out.clarification.question == "Под описание подходят несколько тайтлов. Какой из них вы ищете?"
    assert {o.label for o in out.clarification.options} == {"Небо (фильм, 2010)", "Код (фильм, 1995)"}
    assert {o.refined_query for o in out.clarification.options} == {
        "Найди именно фильм «Небо» 2010 года", "Найди именно фильм «Код» 1995 года"}


def test_identify_nothing_confirmed_asks_guiding_question_instead_of_list():
    out = run(IDENTIFY, FakeLLM())
    assert out.items == []
    clar = out.clarification
    # Страна у трёх кандидатов разная — вопрос по ней отсекает больше, чем «фильм или сериал».
    assert clar.question == "Откуда он?"
    assert {o.label for o in clar.options} == {"Россия", "Франция", "Южная Корея"}
    assert "q, страна — Франция" in {o.refined_query for o in clar.options}


def test_named_title_is_kept_when_description_contradicts_conditions():
    llm = FakeLLM({("movie:1", "s-1"): ("no", "Лётчики-истребители ведут воздушные бои над морем")})
    out = run({"filters": {"title": "Небо"}, "required_semantic": ["айтишники"]}, llm)
    assert [t.id for t in out.items] == [1]
    reason = out.items[0].reasons[0]
    assert reason.condition_id == "named" and reason.condition_label == "Найден по названию"
    assert reason.status == "interpreted"
    assert reason.text == ("Тайтл назван в запросе. Описание Иви не подтверждает: «айтишники». "
                           "Вот что в описании сказано:")
    assert reason.evidence[0].quote == "Лётчики-истребители ведут воздушные бои над морем"
    assert all(r.condition_id != "s-1" for r in out.items[0].reasons)


def test_title_recognized_from_retelling_survives_strict_no():
    # «Эксперт по крови в полиции», а в описании «судмедэксперт»: проверка говорит «нет», тайтл тот.
    llm = FakeLLM({("movie:1", "s-1"): ("no", "Лётчики-истребители ведут воздушные бои над морем")})
    out = run({"intent": "identify", "required_semantic": ["история про подводников"],
               "recognized_titles": ["Небо"]}, llm)
    assert [(t.table, t.id) for t in out.items] == [("movie", 1)] and out.clarification is None
    (reason,) = out.items[0].reasons
    assert reason.condition_id == "named" and reason.condition_label == "Узнан по деталям запроса"
    assert reason.text == ("Модель узнала тайтл по приметам из запроса. В описании Иви этих деталей нет, "
                           "поэтому совпадение не подтверждено: «история про подводников».")
    # Цитата «описание говорит другое» у узнанного по пересказу только сбивает — её нет.
    assert reason.evidence == []


def test_recognized_title_gets_one_reason_for_all_unconfirmed_conditions_and_scene_is_named():
    llm = FakeLLM({("movie:1", "s-1"): ("yes", "Лётчики-истребители ведут воздушные бои над морем")})
    out = run({"intent": "identify", "required_semantic": ["лётчики", "герой по имени Докс"],
               "scene": {"objects": ["стакан", "автомобиль"], "actions": ["стоит"]},
               "recognized_titles": ["Небо"]}, llm)
    reasons = out.items[0].reasons
    assert [r.condition_id for r in reasons] == ["named", "s-1"]
    assert reasons[0].text.endswith("не подтверждено: «герой по имени Докс», сцена из фрагмента.")
    assert "стакан" not in " ".join(r.text + r.condition_label for r in reasons)


def test_unrecognized_identify_title_with_no_is_still_dropped():
    llm = FakeLLM({("movie:1", "s-1"): ("no", None)})
    out = run({"intent": "identify", "required_semantic": ["история"]}, llm)
    assert all(t.id != 1 for t in [*out.items, *out.unverified_items])


def test_progress_reports_stages_in_order_before_result():
    stages = []
    out = run({"required_semantic": ["история про лётчиков"]},
              FakeLLM({("movie:1", "s-1"): ("yes", "Лётчики")}),
              progress=lambda stage, data: stages.append((stage, data)))
    assert [s for s, _ in stages] == ["parse", "retrieval", "check"]
    parse, retrieval, check = (d for _, d in stages)
    assert parse["interpretation"]["semantic_conditions"][0]["value"] == "история про лётчиков"
    assert parse["route_reason"] == out.trace.route_reason and parse["parser"] == out.trace.models.parser
    assert retrieval["candidates_after_filter"] == out.trace.candidates_after_filter
    assert retrieval["top"] and check == {"candidates": len(retrieval["top"]), "conditions": 1}
