"""Сужение кандидатов бинарными вопросами при поиске конкретного тайтла (`intent=identify`).

Когда отбор не уверен в лидере, проверка топ-8 может отрезать искомый тайтл. Тогда вместо
проверки берём пул из `NARROW_POOL` первых кандидатов отбора и спрашиваем признак каталога,
который делит пул ближе всего к пополам: фильм или сериал, до или после года, российский или
зарубежный, жанр. У каждого вопроса есть «не помню» (признак пропускается) и «хватит» (проверить
то, что осталось). Ответы режут пул как фильтр, а не меняют текст запроса: разбор запроса
берётся из кэша LLM, отсечение детерминированное. Проверка условий идёт один раз, когда в пуле
осталось не больше `k_check` кандидатов, после `MAX_CUTS` отсекающих ответов или когда делить
больше нечем.

Замер 06.12.2026 (офлайн, отбор F2 на прод-векторах чанков, 45 точных пересказов из
`ml/eval/known-item-queries.json` и 33 размытых без имён и дат): когда лидер стоит в топ-2 и
у BM25, и у векторов, цель на 1-м месте во всех 61 случаях; все 7 целей ниже 8-го места —
среди остальных 17, и все в топ-40. Порог подобран на тех же данных: выборка мала, перепроверить
на новых запросах.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ivi_ml.catalog import CatalogItem
from ivi_ml.contracts import (
    Clarification,
    ClarificationOption,
    NarrowingAnswer,
    NarrowingState,
)
from ivi_ml.retrieval import Hit, Retrieval

NARROW_POOL = 40  # сколько первых кандидатов отбора разбирать вопросами
CONFIDENT_RANK = 2  # лидер в топ-2 обоих списков RRF — вопросов не задаём
MAX_CUTS = 3  # отсекающих ответов («не помню» не считается)
ERA_YEARS = (1970, 1980, 1990, 2000, 2005, 2010, 2015, 2020)
ERA_MARGIN = 2  # люди путают год на пару лет: тайтл у границы остаётся по обе стороны
MIN_GAIN = 0.8  # вопрос, после которого в среднем остаётся больше 80 % пула, не задаём
RU_COUNTRIES = frozenset({"Россия", "СССР"})
UNKNOWN_COUNTRY = "Unknown"
# Признак → вес цены вопроса: на тип и время человек отвечает увереннее, чем на жанр.
WEIGHTS = {"type": 1.0, "era": 1.0, "country": 1.1, "genre": 1.4}
# Жанры, на которые человек ответит «да/нет». Служебные метки каталога («Российские»,
# «Сериалы») и размытые («Драмы», «Приключения») не спрашиваем.
GENRE_QUESTIONS = {
    "Комедии": ("Это комедия?", "Комедия", "Не комедия"),
    "Ужасы": ("Это ужасы?", "Ужасы", "Не ужасы"),
    "Фантастика": ("Это фантастика?", "Фантастика", "Не фантастика"),
    "Фэнтези": ("Это фэнтези?", "Фэнтези", "Не фэнтези"),
    "Военные": ("Это про войну?", "Про войну", "Не про войну"),
    "Детективы": ("Это детектив?", "Детектив", "Не детектив"),
    "Криминал": ("Это про криминал?", "Про криминал", "Не про криминал"),
    "Мелодрамы": ("Это мелодрама?", "Мелодрама", "Не мелодрама"),
    "Боевики": ("Это боевик?", "Боевик", "Не боевик"),
    "Аниме": ("Это аниме?", "Аниме", "Не аниме"),
    "Для детей": ("Это для детей?", "Для детей", "Не для детей"),
    "Спорт": ("Это про спорт?", "Про спорт", "Не про спорт"),
    "Исторические": ("Это исторический?", "Исторический", "Не исторический"),
    "Биография": ("Это биография?", "Биография", "Не биография"),
    "Мюзикл": ("Это мюзикл?", "Мюзикл", "Не мюзикл"),
}
DONT_REMEMBER = "Не помню"
STOP_LABEL = "Хватит, покажите, что есть"


def needs_narrowing(retrieval: Retrieval, k_check: int) -> bool:
    """Вопросы нужны, если кандидатов больше, чем уходит на проверку, тайтл не узнан по пересказу
    и лидер не стоит в топ-`CONFIDENT_RANK` и у BM25, и у векторов. Без векторов (режим B)
    признака уверенности нет — сужение выключено."""
    rt = retrieval.trace
    if rt.get("method") != "bm25+dense" or rt.get("recognized") or len(retrieval.hits) <= k_check:
        return False
    ranks = retrieval.hits[0].ranks
    far = CONFIDENT_RANK + 1
    return not (ranks.get("bm25", far) <= CONFIDENT_RANK and ranks.get("dense", far) <= CONFIDENT_RANK)


def keeps(item: CatalogItem, answer: NarrowingAnswer) -> bool:
    """Остаётся ли тайтл после ответа. Если признака у тайтла нет, ответ его не отсекает."""
    if not answer.cuts:
        return True
    kind, _, arg = answer.value.partition(":")
    if answer.feature == "type":
        return item.table == answer.value
    if answer.feature == "era":
        if not item.years:
            return True
        year = int(arg)
        return min(item.years) < year + ERA_MARGIN if kind == "before" else max(item.years) >= year - ERA_MARGIN
    if answer.feature == "country":
        countries = set(item.origin_countries) - {UNKNOWN_COUNTRY}
        if not countries:
            return True
        return bool(countries & RU_COUNTRIES) if answer.value == "ru" else bool(countries - RU_COUNTRIES)
    if answer.feature == "genre":
        return not item.genres or (arg in item.genres) == (kind == "yes")
    return True


def answer_label(answer: NarrowingAnswer) -> str | None:
    """Подпись чипа. У «не помню» и «хватит» чипа нет."""
    if not answer.cuts:
        return None
    kind, _, arg = answer.value.partition(":")
    if answer.feature == "type":
        return "Фильм" if answer.value == "movie" else "Сериал"
    if answer.feature == "era":
        return f"До {arg} года" if kind == "before" else f"{arg} год или позже"
    if answer.feature == "country":
        return "Российский или советский" if answer.value == "ru" else "Зарубежный"
    _, yes, no = GENRE_QUESTIONS.get(arg, (None, arg, f"Не {arg.lower()}"))
    return yes if kind == "yes" else no


def _asked(answer: NarrowingAnswer) -> str:
    """Ключ уже заданного вопроса: тип и страну спрашиваем один раз, год — по каждой границе, жанр — по каждому."""
    if answer.feature in ("era", "genre") and ":" in answer.value:
        return f"{answer.feature}:{answer.value.partition(':')[2]}"
    return answer.feature


@dataclass(frozen=True)
class Question:
    key: str
    text: str
    options: tuple[NarrowingAnswer, NarrowingAnswer, NarrowingAnswer]  # да-сторона, нет-сторона, «не помню»
    cost: float


def _question(key: str, text: str, a: NarrowingAnswer, b: NarrowingAnswer, skip: NarrowingAnswer,
              items: Sequence[CatalogItem], weight: float) -> Question | None:
    n = len(items)
    left = sum(keeps(it, a) for it in items)
    right = sum(keeps(it, b) for it in items)
    if min(left, right) == 0 or (left == n and right == n):
        return None
    # Ожидаемый остаток: сторону выбирают с вероятностью, пропорциональной её размеру.
    expected = (left * left + right * right) / (left + right)
    if expected > MIN_GAIN * n:
        return None
    return Question(key, text, (a, b, skip), expected * weight)


def _questions(items: Sequence[CatalogItem], asked: set[str]) -> list[Question]:
    found: list[Question | None] = []
    if "type" not in asked:
        found.append(_question(
            "type", "Это фильм или сериал?",
            NarrowingAnswer(feature="type", value="movie"), NarrowingAnswer(feature="type", value="compilation"),
            NarrowingAnswer(feature="type", value="skip"), items, WEIGHTS["type"]))
    if "era" not in asked:
        eras = [_question(
            f"era:{year}", f"Он вышел до {year} года или позже?",
            NarrowingAnswer(feature="era", value=f"before:{year}"),
            NarrowingAnswer(feature="era", value=f"since:{year}"),
            NarrowingAnswer(feature="era", value="skip"), items, WEIGHTS["era"])
            for year in ERA_YEARS if f"era:{year}" not in asked]
        eras = [q for q in eras if q is not None]
        if eras:
            found.append(min(eras, key=lambda q: q.cost))
    if "country" not in asked:
        found.append(_question(
            "country", "Он российский (или советский) или зарубежный?",
            NarrowingAnswer(feature="country", value="ru"), NarrowingAnswer(feature="country", value="foreign"),
            NarrowingAnswer(feature="country", value="skip"), items, WEIGHTS["country"]))
    for genre, (text, _, _) in GENRE_QUESTIONS.items():
        if f"genre:{genre}" in asked:
            continue
        found.append(_question(
            f"genre:{genre}", text,
            NarrowingAnswer(feature="genre", value=f"yes:{genre}"), NarrowingAnswer(feature="genre", value=f"no:{genre}"),
            NarrowingAnswer(feature="genre", value=f"skip:{genre}"), items, WEIGHTS["genre"]))
    return [q for q in found if q is not None]


def next_question(items: Sequence[CatalogItem], answers: Sequence[NarrowingAnswer]) -> Question | None:
    """Самый дешёвый вопрос: меньше всего ожидаемый остаток с поправкой на то, как уверенно на него отвечают.
    При равенстве — порядок признаков: тип, время, страна, жанры."""
    # «Не помню» про год (ключ `era`) снимает все вопросы о годе: другая граница не вспомнится лучше.
    asked = {_asked(a) for a in answers}
    candidates = _questions(items, asked)
    return min(candidates, key=lambda q: q.cost) if candidates else None


@dataclass(frozen=True)
class Narrowing:
    hits: list[Hit]  # оставшиеся кандидаты пула, в порядке отбора
    state: NarrowingState
    question: Question | None


def narrow(hits: Sequence[Hit], answers: Sequence[NarrowingAnswer], k_check: int) -> Narrowing:
    """Пул — первые `NARROW_POOL` кандидатов отбора; ответы режут его по порядку. Вопрос — пока
    осталось больше `k_check`, отсекающих ответов меньше `MAX_CUTS` и не нажато «хватит»."""
    pool = list(hits[:NARROW_POOL])
    labeled = [a.model_copy(update={"label": answer_label(a)}) for a in answers]
    left = [h for h in pool if all(keeps(h.item, a) for a in labeled)]
    state = NarrowingState(pool=len(pool), remaining=len(left), answers=labeled)
    stopped = any(a.feature == "stop" for a in labeled)
    question = None
    if left and not stopped and len(left) > k_check and sum(a.cuts for a in labeled) < MAX_CUTS:
        question = next_question([h.item for h in left], labeled)
    return Narrowing(left, state, question)


def narrowing_clarification(question: Question, state: NarrowingState) -> Clarification:
    """Вопрос с двумя сторонами, «не помню» и «хватит»; у вариантов — ответ сужения, а не новый текст."""
    yes, no, skip = question.options
    stop = NarrowingAnswer(feature="stop", value="")
    labels = (answer_label(yes), answer_label(no), DONT_REMEMBER, STOP_LABEL)
    options = [
        ClarificationOption(id=f"narrow:{a.feature}:{a.value}", label=label, narrowing=a)
        for a, label in zip((yes, no, skip, stop), labels)
    ]
    return Clarification(
        question=f"{question.text} Кандидатов: {state.remaining}.",
        options=options,
        allow_free_text=True,
    )


def narrowing_assumption(state: NarrowingState) -> str | None:
    labels = [a.label for a in state.answers if a.label]
    if not labels:
        return None
    return (f"Кандидаты сужены по вашим ответам ({', '.join(labels).lower()}): "
            f"из {state.pool} ближайших по описанию осталось {state.remaining}.")


EMPTY_REASON = "Под ваши ответы не подошёл ни один из {pool} ближайших по описанию тайтлов. Снимите один из ответов."
