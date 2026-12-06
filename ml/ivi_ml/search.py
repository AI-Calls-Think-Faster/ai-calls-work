"""Сервис поиска: InputContext + история просмотров → ядро ответа в контракте фронта.

Цепочка: разбор запроса LLM (`QueryParser`) → отбор по каталогу (`Retriever`) → условия,
причины и трасса (`SearchOutcome`). Карточки тайтлов, `request_id` и шаги разбора медиа
добавляет бэкенд — ML отдаёт тайтлы ключом (table, id).

Статусы условий:
- поле каталога (жанр, страна, годы…) — `confirmed` всегда, это фильтр отбора;
- смысловое условие с проверкой (`checker`, `ivi_ml/evidence.py`) — `confirmed`, только если
  LLM нашла в карточке дословную цитату. Тайтл с `no` отбрасывается, с `unknown` уходит в
  `unverified_items`. Отсюда честная пустая выдача на смысловых запросах;
- без проверки (нет `checker` или все модели отказали) — `interpreted`: тайтл найден по
  близости описания, цитата — ближайшее предложение синопсиса.
Пожелания («для вечера с друзьями») не проверяются никогда: они влияют только на порядок.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from ivi_ml.catalog import CatalogItem, matches
from ivi_ml.enrichment import CARD_KINDS, locate_quote
from ivi_ml.evidence import Check, CheckCondition, CheckReport, EvidenceChecker, decide, quote_in_card
from ivi_ml.contracts import (
    Clarification,
    ClarificationOption,
    Condition,
    Evidence,
    InputContext,
    Interpretation,
    NarrowingAnswer,
    NarrowingState,
    RankedTitle,
    Reason,
    SearchOutcome,
    SearchFilters,
    SearchModels,
    SearchQuery,
    SearchTimings,
    SearchTrace,
    TraceFilter,
    UnverifiedTitle,
)
from ivi_ml.narrowing import (
    EMPTY_REASON as NARROWING_EMPTY_REASON,
    NARROW_POOL,
    narrow,
    narrowing_assumption,
    narrowing_clarification,
    needs_narrowing,
)
from ivi_ml.query_parser import ParseResult
from ivi_ml.retrieval import CatalogKey, Method, Retrieval, Retriever, search_mode, tokenize

logger = logging.getLogger(__name__)

DEFAULT_K = 5
# Сколько кандидатов отбора проверять: одна пачка — один вызов LLM. У ключа МАИ один
# параллельный запрос, вторая пачка удваивала бы ожидание (~20 → ~40 с); замер 05.12 на
# 4 живых запросах: 8 и 16 кандидатов дали ту же выдачу.
DEFAULT_K_CHECK = 8
# Превью дольше этого уже не помогает: основной разбор идёт ~20 с, а gpt-oss отвечает за ~1 с.
PREVIEW_TIMEOUT_S = 8.0
# Сколько пулов сужения держать в памяти: на шаг — 40 ссылок на тайтлы каталога, копий нет.
POOL_CACHE_SIZE = 256

TABLE_LABELS = {"movie": "Фильм", "compilation": "Сериал"}

ROUTE_REASONS = {
    "filters": "Все условия — поля каталога: отбор фильтрами и сортировка по рейтингу Иви, без смыслового поиска.",
    "semantic": "Полей каталога в запросе нет: смысловой поиск по описаниям всего каталога.",
    "hybrid": "Поля каталога сужают выбор, внутри — смысловой поиск по описаниям.",
}
NO_CONDITIONS_REASON = "Условий в запросе нет: подборка по рейтингу Иви."

UNCHECKED_ASSUMPTION = (
    "Смысловые условия сопоставлены с описаниями каталога по близости текста и ещё не проверены по фактам."
)
CHECKED_ASSUMPTION = (
    "Смысловые условия проверены по описанию Иви: выполненным считается только условие, "
    "для которого в карточке нашлась дословная цитата."
)
EXCLUSIONS_ASSUMPTION = (
    "Исключения проверены по описанию Иви: тайтлы, где исключённое упомянуто, убраны; "
    "тайтлы, где описание об этом молчит, показаны ниже подтверждённых с пометкой."
)
PREFERENCES_ASSUMPTION = "Пожелания учтены в порядке выдачи по близости текста и по фактам не проверялись."
CHECK_FAILED_ASSUMPTION = (
    "Проверка условий по описанию сейчас недоступна: непроверенные тайтлы показаны отдельно, без подтверждения."
)


class Parser(Protocol):
    async def parse(self, ctx: InputContext) -> ParseResult: ...


# --- условия запроса --------------------------------------------------------------------

def _years_value(y_from: int | None, y_to: int | None) -> str | None:
    if y_from is not None and y_to is not None:
        return str(y_from) if y_from == y_to else f"{y_from}–{y_to}"
    if y_from is not None:
        return f"с {y_from}"
    if y_to is not None:
        return f"до {y_to}"
    return None


def _filter_rows(f: SearchFilters) -> list[tuple[str, str, str]]:
    """Заполненные поля фильтра: (поле, подпись, значение). Порядок — как в карточке."""
    rows: list[tuple[str, str, str | None]] = [
        ("title", "Название", f.title),
        ("content_type", "Тип", TABLE_LABELS.get(f.content_type) if f.content_type else None),
        ("genres", "Жанр", ", ".join(f.genres) or None),
        ("excluded_genres", "Без жанра", ", ".join(f.excluded_genres) or None),
        ("categories", "Категория", ", ".join(f.categories) or None),
        ("origin_country", "Страна", ", ".join(f.origin_country) or None),
        ("years", "Годы", _years_value(f.year_from, f.year_to)),
        ("age_max", "Возраст", f"до {f.age_max}+" if f.age_max is not None else None),
        ("rating_min", "Рейтинг Иви", f"от {f.rating_min:g}" if f.rating_min is not None else None),
    ]
    return [(field, label, value) for field, label, value in rows if value]


def group_text(f: SearchFilters) -> str:
    """Группа фильтров одной строкой: «страна Франция, жанр Комедии»."""
    return ", ".join(f"{label.lower()} {value}" for _, label, value in _filter_rows(f))


def filter_conditions(q: SearchQuery) -> list[Condition]:
    """Жёсткие условия: каждое проверяется полем каталога. Группы «или» — одним условием."""
    conds = [
        Condition(id=f"f-{field}", kind="filter", field=field, label=label, value=value)
        for field, label, value in _filter_rows(q.filters)
    ]
    if q.filter_alternatives:
        conds.append(Condition(id="f-alternatives", kind="filter", field="alternatives", label="Один из вариантов",
                               value=" или ".join(group_text(g) for g in q.filter_alternatives)))
    return conds


def _scene_value(q: SearchQuery) -> str | None:
    if q.scene is None:
        return None
    s = q.scene
    parts = [*s.actions, *s.setting, *(x for x in [s.era] if x), *s.characters, *s.objects]
    return ", ".join(dict.fromkeys(parts)) or (", ".join(s.quotes) or None)


def _reference_value(q: SearchQuery) -> list[str]:
    values = []
    for r in q.references:
        details = [x for x in [TABLE_LABELS.get(r.content_type or "", ""), str(r.year) if r.year else ""] if x]
        values.append(f"{r.title} ({', '.join(details)})" if details else r.title)
    return values


def _source_phrase(value: str, phrases: list[str]) -> str | None:
    """Фрагмент исходного запроса, из которого модель взяла условие: по общим основам слов."""
    stems = set(tokenize(value))
    if not stems:
        return None
    best = max(phrases, key=lambda p: len(stems & set(tokenize(p))), default=None)
    return best if best is not None and stems & set(tokenize(best)) else None


def build_interpretation(q: SearchQuery) -> Interpretation:
    phrases = q.source_phrases
    hard = filter_conditions(q)
    for c in hard:
        c.source_phrase = _source_phrase(c.value, phrases)

    def conds(kind: str, field: str, label: str, values: list[str], prefix: str) -> list[Condition]:
        return [
            Condition(id=f"{prefix}-{i}", kind=kind, field=field, label=label, value=v,
                      source_phrase=_source_phrase(v, phrases))
            for i, v in enumerate(values, start=1)
        ]

    semantic = conds("semantic", "required_semantic", "Условие", q.required_semantic, "s")
    semantic += conds("semantic", "persons", "Актёр или режиссёр", q.persons, "s-person")
    scene = _scene_value(q)
    if scene:
        semantic.append(Condition(id="s-scene", kind="semantic", field="scene", label="Сцена из фрагмента",
                                  value=scene, source_phrase=phrases[0] if phrases else None))
    excluded = conds("exclude", "excluded_semantic", "Исключить", q.excluded_semantic, "x")
    preferences = conds("preference", "preferences", "Пожелание", q.preferences, "p")
    preferences += conds("preference", "references", "Похоже на", _reference_value(q), "p-ref")

    assumptions = [UNCHECKED_ASSUMPTION] if semantic or preferences else []
    return Interpretation(hard_filters=hard, semantic_conditions=semantic, excluded=excluded,
                          preferences=preferences, assumptions=assumptions)


def has_conditions(i: Interpretation) -> bool:
    return bool(i.hard_filters or i.semantic_conditions or i.excluded or i.preferences)


# --- причины по тайтлу ------------------------------------------------------------------

_SENTENCE = re.compile(r"(?<=[.!?…])\s+")


def best_sentence(text: str, query: str) -> tuple[str | None, int]:
    """Предложение синопсиса с наибольшим числом общих с запросом основ слов и само это число."""
    stems = set(tokenize(query))
    best, best_overlap = None, 0
    for sentence in _SENTENCE.split(text.strip()):
        overlap = len(stems & set(tokenize(sentence)))
        if overlap > best_overlap:
            best, best_overlap = sentence, overlap
    return best, best_overlap


def _catalog_evidence(item: CatalogItem, quote: str | None) -> Evidence:
    """Источник цитаты: описание Иви или внешний текст / факт карточки (`locate_quote`)."""
    if quote and (item.fragments or item.features) and not quote_in_card(quote, item.evidence_text):
        found = locate_quote(item, quote)
        if found is not None:
            return Evidence(source="enrichment", title=found[0], url=found[1], quote=quote)
    # У сериалов /watch/<id> на ivi.ru отдаёт 404 (проверено 04.12) — ссылку не выдумываем.
    url = item.ivi_url if item.table == "movie" else None
    return Evidence(source="catalog", title="Описание Иви", url=url, quote=quote)


_SOURCE_WORDS = {  # что проверялось — в именительном и предложном падеже, «не подтверждает(ют)»
    False: ("Описание Иви", "в описании Иви", "не подтверждает", "не упоминает"),
    True: ("Описание Иви и справочные данные", "в описании Иви и справочных данных",
           "не подтверждают", "не упоминают"),
}


def _texts(item: CatalogItem | None) -> tuple[str, str, str, str]:
    """Как назвать человеку то, что проверялось: только описание Иви или ещё внешние данные."""
    return _SOURCE_WORDS[item is not None and bool(item.fragments or item.features)]


def _best_text_sentence(item: CatalogItem, query: str) -> tuple[str | None, int]:
    """Лучшее по словам предложение: описание Иви, затем русские внешние тексты (без спойлеров)."""
    best = best_sentence(item.evidence_text, query)
    for frag in item.fragments:
        if frag.lang == "ru" and frag.kind in CARD_KINDS:
            cand = best_sentence(frag.body, query)
            if cand[1] > best[1]:
                best = cand
    return best


def years_label(years: tuple[int, ...]) -> str | None:
    if not years:
        return None
    return str(years[0]) if min(years) == max(years) else f"{min(years)}–{max(years)}"


def _field_value(item: CatalogItem, field: str) -> str | None:
    values = {
        "title": item.title,
        "content_type": TABLE_LABELS[item.table],
        "genres": ", ".join(item.genres),
        "excluded_genres": ", ".join(item.genres),
        "categories": ", ".join(item.categories),
        "origin_country": item.country,
        "years": years_label(item.years),
        "age_max": f"{item.age}+" if item.age is not None else None,
        "rating_min": f"{item.rating:g}" if item.rating is not None else None,
    }
    return values.get(field) or None


def meta_summary(item: CatalogItem) -> str:
    parts = [
        TABLE_LABELS[item.table],
        years_label(item.years),
        item.country,
        ", ".join(item.genres).lower() or None,
    ]
    return " · ".join(p for p in parts if p)


_FIELD_KEYS = {"years": ("year_from", "year_to")}


def field_matches(item: CatalogItem, filters: SearchFilters | None, field: str) -> bool:
    """Выполнено ли у тайтла одно поле фильтра. Без фильтров считаем выполненным."""
    if filters is None or field == "alternatives":
        return True
    keys = _FIELD_KEYS.get(field, (field,))
    return matches(item, SearchFilters(**{k: getattr(filters, k) for k in keys}))


def build_reasons(
    item: CatalogItem, interp: Interpretation, groups: list[SearchFilters] = (),
    filters: SearchFilters | None = None,
) -> tuple[str, list[Reason]]:
    """Короткая причина для карточки и причины по каждому условию. `groups` — группы «или» запроса.

    `filters` нужны, когда тайтл мог пройти мимо фильтра: названный по имени «Декстер» при
    «фильм» в запросе. Тогда условие не подтверждается, а честно показывает расхождение.
    """
    reasons: list[Reason] = []
    for c in interp.hard_filters:
        if c.field == "alternatives":
            group = next((g for g in groups if matches(item, g)), None)
            actual = group_text(group) if group is not None else None
        else:
            actual = _field_value(item, c.field)
        if not field_matches(item, filters, c.field):
            reasons.append(Reason(
                condition_id=c.id, condition_label=c.label, status="interpreted",
                text=f"В запросе: {c.value.lower()}, в каталоге: {(actual or 'не указано').lower()}.",
                evidence=[Evidence(source="catalog", title="Карточка Иви", url=None, quote=actual)],
            ))
            continue
        reasons.append(Reason(
            condition_id=c.id, condition_label=c.label, status="confirmed",
            text=f"{c.label} в каталоге: {actual}." if actual else f"{c.label}: {c.value}.",
            evidence=[Evidence(source="catalog", title="Карточка Иви", url=None, quote=actual)],
        ))

    # Короткая причина — цитата по смысловому условию; по мягкому пожеланию — только если
    # по условиям совпадений нет: «на вечер» не должно перебивать «про айтишников».
    best: dict[str, tuple[str | None, int]] = {"semantic": (None, 0), "preference": (None, 0)}
    for c in [*interp.semantic_conditions, *interp.preferences]:
        quote, overlap = _best_text_sentence(item, c.value)
        if overlap > best[c.kind][1]:
            best[c.kind] = (quote, overlap)
        reasons.append(Reason(
            condition_id=c.id, condition_label=c.value, status="interpreted",
            text=("Ближайший по словам фрагмент описания, по фактам не проверено:" if quote
                  else "Тайтл найден по близости описания; по фактам не проверено."),
            evidence=[_catalog_evidence(item, quote)] if quote else [],
        ))

    summary = best["semantic"][0] or best["preference"][0] or meta_summary(item)
    return summary, reasons


def check_conditions(interp: Interpretation) -> list[CheckCondition]:
    """Что отдаётся на проверку: смысловые условия и исключения. Пожелания — нет."""
    return [
        *(CheckCondition(c.id, "require", c.value) for c in interp.semantic_conditions),
        *(CheckCondition(c.id, "exclude", c.value) for c in interp.excluded),
    ]


def _condition_phrase(c: CheckCondition) -> str:
    quoted = f"«{c.text}»"
    return f"отсутствие {quoted}" if c.kind == "exclude" else quoted


def shown_condition(c: Condition) -> str:
    """Как условие показать человеку. Сцена из фрагмента — перечень предметов и действий для
    проверки моделью, а человеку он ничего не объясняет: её называем сценой."""
    return c.label if c.field == "scene" else c.value


def missing_text(c: Condition, item: CatalogItem | None = None) -> str:
    what, where, not_confirm, _ = _texts(item)
    if c.field == "scene":
        return f"Сцену из фрагмента {what[0].lower()}{what[1:]} {not_confirm}"
    return f"«{c.value}» — {where} об этом ничего нет"


NAMED_BY_TITLE = "title"
NAMED_BY_RETELLING = "retelling"
# condition_id причины «почему тайтл показан без подтверждения» — фронт рисует её отдельно.
NAMED_REASON_ID = "named"


def _named_reason(item: CatalogItem, unconfirmed: list[tuple[Condition, Check | None]], named: str) -> Reason:
    """Одна причина вместо пометки под каждым условием: откуда тайтл и чего описание не подтвердило.

    Противоречие из описания показываем, только когда тайтл назван по имени: тогда расхождение
    с запросом — полезная новость. Узнанный по пересказу тайтл ставит модель, а пересказ часто
    неточен («Докс» при «Декстере Моргане» в описании) — цитата «описание говорит другое» там
    только сбивает.
    """
    details = ", ".join(
        "сцена из фрагмента" if c.field == "scene" else f"«{c.value}»" for c, _ in unconfirmed)
    if named == NAMED_BY_TITLE:
        contra = [ch.quote for _, ch in unconfirmed
                  if ch is not None and ch.verdict == "no" and ch.quote and not ch.downgraded]
        what, _, not_confirm, _ = _texts(item)
        text = f"Тайтл назван в запросе. {what} {not_confirm}: {details}."
        if contra:
            text += " Вот что там сказано:" if item.fragments or item.features else " Вот что в описании сказано:"
        return Reason(condition_id=NAMED_REASON_ID, condition_label="Найден по названию", status="interpreted",
                      text=text, evidence=[_catalog_evidence(item, q) for q in dict.fromkeys(contra)])
    return Reason(condition_id=NAMED_REASON_ID, condition_label="Узнан по деталям запроса", status="interpreted",
                  text=("Модель узнала тайтл по приметам из запроса. "
                        f"{_texts(item)[1][0].upper()}{_texts(item)[1][1:]} этих деталей нет, "
                        f"поэтому совпадение не подтверждено: {details}."))


def build_checked_reasons(
    item: CatalogItem, interp: Interpretation, checks: dict[str, Check], groups: list[SearchFilters] = (),
    filters: SearchFilters | None = None, *, named: str | None = None,
) -> tuple[str, list[Reason], list[str]]:
    """Причины тайтла после проверки: короткая причина, причины по условиям, чего не хватило.

    Невыполненное условие попадает только в «чего не хватило»: в причинах ему не место, иначе
    одно и то же стоит и под «не хватило», и под «подтверждено». `named` — тайтл назван
    по имени или узнан по пересказу и показан без подтверждения условий: тогда пробел
    пишется в причинах с пометкой, откуда тайтл.
    """
    filters_only = Interpretation(hard_filters=interp.hard_filters, preferences=interp.preferences)
    meta, reasons = build_reasons(item, filters_only, groups, filters)
    # Пожелание без найденного фрагмента ничем не подкреплено — не показываем.
    pref_reasons = [r for r in reasons[len(interp.hard_filters):] if r.evidence]
    reasons = reasons[:len(interp.hard_filters)]

    summary, missing, unconfirmed = None, [], []
    for c in interp.semantic_conditions:
        check = checks.get(c.id)
        if check is not None and check.verdict == "yes":
            summary = summary or check.quote
            ev = _catalog_evidence(item, check.quote)
            reasons.append(Reason(
                condition_id=c.id, condition_label=shown_condition(c), status="confirmed",
                text="Совпадение в описании Иви:" if ev.source == "catalog" else f"Совпадение — {ev.title}:",
                evidence=[ev],
            ))
        elif named:
            unconfirmed.append((c, check))
        else:
            missing.append(missing_text(c, item))
    if unconfirmed:
        # Главное объяснение, почему тайтл в выдаче, — первым.
        reasons.insert(0, _named_reason(item, unconfirmed, named))
    for c in interp.excluded:
        check = checks.get(c.id)
        if check is not None and check.verdict == "no" and check.quote:
            summary = summary or check.quote
            ev = _catalog_evidence(item, check.quote)
            reasons.append(Reason(
                condition_id=c.id, condition_label=f"Без «{c.value}»", status="confirmed",
                text=("Описание Иви прямо говорит, что этого нет:" if ev.source == "catalog"
                      else f"{ev.title} прямо говорит, что этого нет:"),
                evidence=[ev],
            ))
        else:
            # Молчание описания не повод убирать тайтл: явное «X нет» в карточках почти не пишут.
            reasons.append(Reason(
                condition_id=c.id, condition_label=f"Без «{c.value}»", status="interpreted",
                text=f"{_texts(item)[0]} {_texts(item)[3]} «{c.value}».",
            ))
    return summary or meta, [*reasons, *pref_reasons], missing


def _title_options(found: list[CatalogItem]) -> list[ClarificationOption]:
    seen = Counter((it.title, it.table, it.year) for it in found)
    options = []
    for it in found:
        if seen[it.title, it.table, it.year] != 1:  # неразличимые тёзки — уточнение не поможет
            continue
        kind = TABLE_LABELS[it.table].lower()
        year = f", {it.year}" if it.year is not None else ""
        options.append(ClarificationOption(
            id=it.key, label=f"{it.title} ({kind}{year})",
            refined_query=f"Найди именно {kind} «{it.title}»" + (f" {it.year} года" if it.year is not None else "")))
    return options


def title_clarification(found: list[CatalogItem]) -> Clarification | None:
    """Под название подошло несколько тайтлов — вопрос с вариантами «тип, год»."""
    options = _title_options(found)
    if len(options) < 2:
        return None
    return Clarification(question="Под это название подходит несколько тайтлов. Какой из них?", options=options)


IDENTIFY_CHOICE_LIMIT = 4


def choice_clarification(found: list[CatalogItem]) -> Clarification | None:
    """identify: описание подтвердилось у нескольких тайтлов — спросить, какой из них."""
    options = _title_options(found[:IDENTIFY_CHOICE_LIMIT])
    if len(options) < 2:
        return None
    return Clarification(question="Под описание подходят несколько тайтлов. Какой из них вы ищете?", options=options)


def _decade(it: CatalogItem) -> str | None:
    return f"{it.year // 10 * 10}-е" if it.year is not None else None


# Признак → (вопрос, значение у тайтла, дополнение к запросу). Порядок — приоритет при равенстве.
_GUIDES = (
    ("table", "Это фильм или сериал?", lambda it: TABLE_LABELS[it.table], lambda v: f"это {v.lower()}"),
    ("decade", "Примерно когда он вышел?", _decade, lambda v: f"вышел в {v.removesuffix('-е')}-х"),
    ("country", "Откуда он?", lambda it: it.origin_countries[0] if it.origin_countries else None,
     lambda v: f"страна — {v}"),
)


def guiding_clarification(query: str, candidates: list[CatalogItem]) -> Clarification | None:
    """identify: подтверждённых нет — наводящий вопрос по признаку, который лучше делит кандидатов.

    Выбор детерминированный: признак, у которого самая крупная группа кандидатов меньше всего
    (вопрос отсекает больше). Признак, где все кандидаты одинаковы, не спрашиваем.
    """
    best = None
    for name, question, value_of, refine in _GUIDES:
        values = [v for v in (value_of(it) for it in candidates) if v]
        counts = Counter(values)
        if len(counts) < 2 or len(values) < len(candidates):
            continue
        largest = max(counts.values())
        if best is None or largest < best[0]:
            best = (largest, name, question, [v for v, _ in counts.most_common(IDENTIFY_CHOICE_LIMIT)], refine)
    if best is None:
        return None
    _, name, question, values, refine = best
    base = query.strip().rstrip(".")
    return Clarification(question=question, options=[
        ClarificationOption(id=f"{name}:{v}", label=v, refined_query=f"{base}, {refine(v)}" if base else refine(v))
        for v in values
    ])


# --- пустая выдача ----------------------------------------------------------------------

def checked_empty_reason(interp: Interpretation, checked: int, unverified: int) -> str:
    if unverified:
        return ("Ни у одного тайтла описание Иви не подтверждает все условия. "
                "Ниже — тайтлы, где описание не позволяет это проверить.")
    required = ", ".join(f"«{shown_condition(c)}»" for c in interp.semantic_conditions)
    excluded = ", ".join(f"«{c.value}»" for c in interp.excluded)
    if required and excluded:
        why = f"ни у одного не подтверждает {required} без упоминания исключённого {excluded}"
    elif excluded:
        why = f"у каждого упоминает исключённое {excluded}"
    else:
        why = f"ни у одного не подтверждает {required or 'условия запроса'}"
    return f"Проверено {checked} ближайших по описанию тайтлов: описание Иви {why}."


def empty_reason(interp: Interpretation, trace: dict[str, Any]) -> str:
    after_filter = trace.get("candidates_after_filter", 0)
    if after_filter == 0:
        labels = ", ".join(f"{c.label.lower()} {c.value}" for c in interp.hard_filters)
        return f"В каталоге нет тайтлов, где выполнены все условия: {labels}."
    if trace.get("watch_history_status") == "applied" and trace.get("excluded_watched", 0) >= after_filter:
        return "Всё подходящее из каталога уже есть в вашей истории просмотров."
    if interp.excluded and trace.get("excluded", 0):
        return "После исключений по запросу подходящих тайтлов не осталось."
    return "В описаниях каталога не нашлось ничего близкого к запросу."


# --- сервис -----------------------------------------------------------------------------

@dataclass
class SearchService:
    parser: Parser
    retriever: Retriever
    # rrf — гибрид BM25 и векторов (лучший по замеру 05.12, P@3 0,274); без векторов — BM25.
    method: Method | None = None
    k: int = DEFAULT_K
    # Без checker положительные условия остаются interpreted, исключения остаются непроверенными.
    checker: EvidenceChecker | None = None
    k_check: int = DEFAULT_K_CHECK
    # Быстрый предварительный разбор (gpt-oss на Groq, ~1 с против ~20 с у DeepSeek МАИ):
    # только для хода поиска — его кандидаты показываются, пока думает основной парсер.
    # В выдачу не идёт; ошибка, 429 или таймаут просто оставляют экран без превью.
    preview_parser: Parser | None = None
    preview_timeout_s: float = PREVIEW_TIMEOUT_S
    # Пул сужения по ключу разбора: ответы на вопросы режут уже найденные 40 кандидатов,
    # отбор по каталогу (BM25 + кодирование запроса) на каждом шаге не повторяем.
    _pools: OrderedDict[tuple, Retrieval] = field(default_factory=OrderedDict, init=False, repr=False)

    def _method(self) -> Method:
        if self.method is not None:
            return self.method
        return "rrf" if self.retriever.dense_index != "off" else "bm25"

    async def search(
        self, ctx: InputContext, *,
        watched_keys: Collection[CatalogKey] | None = None,
        watch_history_unavailable: bool = False,
        k: int | None = None,
        progress: Progress | None = None,
        narrowing: Sequence[NarrowingAnswer] | None = None,
    ) -> SearchOutcome:
        """`narrowing` — ответы на вопросы сужения (`ivi_ml/narrowing.py`); None — клиент сужение
        не поддерживает (поиск по медиа), тогда вопросов нет и проверка идёт по топу отбора."""
        started = time.perf_counter()
        k = k or self.k
        parse_task = asyncio.ensure_future(self.parser.parse(ctx))
        preview_task = None
        # На шаге сужения кандидаты — пул прошлого шага: черновой разбор их только перепутал бы.
        if progress is not None and self.preview_parser is not None and not narrowing:
            preview_task = asyncio.ensure_future(self._preview(
                ctx, parse_task, progress, started, watched_keys, watch_history_unavailable))
        try:
            parsed = await parse_task
        finally:
            if preview_task is not None:
                preview_task.cancel()
        parse_ms = round((time.perf_counter() - started) * 1000)
        interp = build_interpretation(parsed.query)
        if progress is not None:
            progress("parse", parse_progress(parsed, interp, parse_ms))
        conditions = check_conditions(interp) if self.checker is not None else []
        limit = max(k, self.k_check) if conditions else k
        # Ищут один тайтл: отбор берём глубже, на пул сужения. Вопрос парсера («вспомните деталь»)
        # не мешает: размытый пересказ — как раз тот случай, где сужение нужнее всего.
        narrowable = narrowing is not None and search_mode(parsed.query) == "identify"
        size = max(limit, NARROW_POOL) if narrowable else limit
        pool_key = None
        if narrowable:
            pool_key = (parsed.query.model_dump_json(), self._method(), size,
                        frozenset(watched_keys or ()), watch_history_unavailable)
        retrieval = self._cached_pool(pool_key) if narrowing else None
        if retrieval is None:
            # Отбор — счёт на CPU (BM25, кодирование запроса): не держим цикл событий.
            retrieval = await asyncio.to_thread(
                self.retriever.search, parsed.query, size, self._method(),
                excluded_catalog_keys=watched_keys, watch_history_unavailable=watch_history_unavailable,
                apply_lexical_exclusions=False,
            )
            if pool_key is not None:
                self._remember_pool(pool_key, retrieval)
        narrowed = None
        # Уже отвеченные вопросы применяем всегда: без кэша разбора отбор мог стать «уверенным».
        if narrowable and (narrowing or needs_narrowing(retrieval, limit)):
            narrowed = narrow(retrieval.hits, narrowing, limit)
            retrieval = replace(retrieval, hits=narrowed.hits)
        retrieval = replace(retrieval, hits=retrieval.hits[:limit])
        if progress is not None:
            progress("retrieval", retrieval_progress(
                retrieval, len(self.retriever.items), self.k_check, interp=interp, query=parsed.query))
        question = None
        if narrowed is not None and narrowed.question is not None:
            question = narrowing_clarification(narrowed.question, narrowed.state)
        report = None
        # Пока задаём вопрос, проверку не тратим: её сделаем один раз по суженному пулу.
        if conditions and retrieval.hits and question is None:
            if progress is not None:
                progress("check", {"candidates": len(retrieval.hits), "conditions": len(conditions)})
            report = await self.checker.check(conditions, [h.item for h in retrieval.hits])
        return build_outcome(
            ctx, parsed, retrieval,
            catalog_size=len(self.retriever.items), parse_ms=parse_ms,
            total_ms=round((time.perf_counter() - started) * 1000),
            report=report, k=k,
            narrowing=narrowed.state if narrowed is not None else None, narrowing_question=question,
        )

    def _cached_pool(self, key: tuple | None) -> Retrieval | None:
        """Пул прошлого шага того же разбора. В трассе — честно: векторизации не было, время ≈ 0."""
        if key is None or key not in self._pools:
            return None
        started = time.perf_counter()
        self._pools.move_to_end(key)
        cached = self._pools[key]
        trace = {k: v for k, v in cached.trace.items() if k not in ("embedding_model", "timings_ms")}
        trace["semantic_calls"] = 0
        trace["pool_cached"] = True
        trace["timings_ms"] = {"total_ms": round((time.perf_counter() - started) * 1000)}
        return replace(cached, trace=trace)

    def _remember_pool(self, key: tuple, retrieval: Retrieval) -> None:
        self._pools[key] = retrieval
        self._pools.move_to_end(key)
        while len(self._pools) > POOL_CACHE_SIZE:
            self._pools.popitem(last=False)

    async def _preview(self, ctx: InputContext, main: asyncio.Future, progress: Progress, started: float,
                       watched_keys: Collection[CatalogKey] | None, watch_history_unavailable: bool) -> None:
        """Этап «preview»: кандидаты по быстрому разбору — если он успел раньше основного."""
        try:
            fast = await asyncio.wait_for(self.preview_parser.parse(ctx), self.preview_timeout_s)
            retrieval = await asyncio.to_thread(
                self.retriever.search, fast.query, self.k_check, self._method(),
                excluded_catalog_keys=watched_keys, watch_history_unavailable=watch_history_unavailable,
                apply_lexical_exclusions=False,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 — превью необязательно, поиск идёт дальше
            logger.info("preview skipped: %s: %s", type(error).__name__, str(error)[:200])
            return
        if main.done():  # основной разбор успел раньше — превью уже не нужно
            return
        progress("preview", {"parser": fast.model, "parse_ms": round((time.perf_counter() - started) * 1000),
                             "candidates": candidate_cards(retrieval, self.k_check)})


# Ход поиска по мере выполнения: этап («parse», «retrieval», «check») и то, что о нём уже известно.
# Поля — те же, что потом придут в трассе ответа, чтобы фронт рисовал шаги одним кодом.
Progress = Callable[[str, dict[str, Any]], None]
PROGRESS_TOP = 5


def candidate_cards(
    retrieval: Retrieval, limit: int, interp: Interpretation | None = None, query: SearchQuery | None = None,
) -> list[dict[str, Any]]:
    """Кандидаты для экрана ожидания: ключ, название, годы, постер — по порядку отбора.

    С разбором — ещё `matched`: id условий каталога, которые тайтл уже выполняет. Это факты
    до проверки описания: по ним пользователь может выбрать тайтл, не дожидаясь конца поиска.
    """
    cards = []
    for h in retrieval.hits[:limit]:
        card: dict[str, Any] = {"table": h.item.table, "id": h.item.id, "title": h.item.title,
                                "years": list(h.item.years), "poster": h.item.poster}
        if interp is not None and query is not None:
            card["matched"] = matched_filters(h.item, interp, query)
        cards.append(card)
    return cards


def matched_filters(item: CatalogItem, interp: Interpretation, q: SearchQuery) -> list[str]:
    """id жёстких условий, выполненных карточкой. Названный по имени тайтл мог пройти мимо
    фильтра — поэтому сверяем каждого кандидата, а не считаем выполненным всё."""
    return [
        c.id for c in interp.hard_filters
        if (any(matches(item, g) for g in q.filter_alternatives) if c.field == "alternatives"
            else field_matches(item, q.filters, c.field))
    ]


def route_reason(route: str, interp: Interpretation) -> str:
    return ROUTE_REASONS[route] if has_conditions(interp) else NO_CONDITIONS_REASON


def parse_progress(parsed: ParseResult, interp: Interpretation, parse_ms: int) -> dict[str, Any]:
    q = parsed.query
    return {
        "parse_ms": parse_ms, "parser": parsed.model, "parser_cached": parsed.cached,
        "intent": q.intent, "route": q.route, "route_reason": route_reason(q.route, interp),
        "search_mode": search_mode(q), "interpretation": interp.model_dump(mode="json"),
    }


def retrieval_progress(
    retrieval: Retrieval, catalog_size: int, limit: int = DEFAULT_K_CHECK, *,
    interp: Interpretation | None = None, query: SearchQuery | None = None,
) -> dict[str, Any]:
    rt = retrieval.trace
    timings = rt.get("timings_ms", {})
    return {
        "retrieval_ms": timings.get("total_ms", timings.get("filter_ms")),
        "retrieval_method": rt.get("method", "none"), "embedding": rt.get("embedding_model"),
        "candidates_total": catalog_size, "candidates_after_filter": rt.get("candidates_after_filter", 0),
        "watch_history_status": rt.get("watch_history_status", "empty"),
        "excluded_watched": rt.get("excluded_watched", 0),
        "top": [h.item.title for h in retrieval.hits[:PROGRESS_TOP]],
        "candidates": candidate_cards(retrieval, limit, interp, query),
    }


def query_text(ctx: InputContext) -> str:
    return ctx.user_query or ctx.extracted_text or ctx.media_context or ""


def build_outcome(
    ctx: InputContext, parsed: ParseResult, retrieval: Retrieval, *,
    catalog_size: int, parse_ms: int | None = None, total_ms: int = 0,
    report: CheckReport | None = None, k: int | None = None,
    narrowing: NarrowingState | None = None, narrowing_question: Clarification | None = None,
) -> SearchOutcome:
    """Разбор + отбор → ответ. Чистая функция: на ней держатся тесты без LLM.

    `narrowing_question` — вопрос сужения: кандидаты ещё не проверены, поэтому выдачи нет, только вопрос."""
    q = parsed.query
    interp = build_interpretation(q)
    rt = retrieval.trace

    clarification = Clarification(question=q.clarification) if q.clarification else None
    # Вопрос сужения заменяет вопрос парсера: свободный ответ у него тоже есть. После ответов
    # общий вопрос парсера не повторяем — человек уже уточнял.
    if narrowing_question is not None or (narrowing is not None and narrowing.answers):
        clarification = narrowing_question
    # Без единого условия выдача по рейтингу ничего не говорит о запросе — только вопрос.
    show_items = (has_conditions(interp) or clarification is None) and narrowing_question is None

    # Подтверждённые полностью, затем — где описание молчит об исключённом.
    confirmed: list[tuple[CatalogItem, str, list[Reason]]] = []
    unmentioned: list[tuple[CatalogItem, str, list[Reason]]] = []
    # Названные по имени или узнанные по пересказу, у которых описание не подтвердило условия.
    named_picks: list[tuple[CatalogItem, str, list[Reason]]] = []
    unverified: list[UnverifiedTitle] = []
    unverified_items: list[CatalogItem] = []
    conditions = check_conditions(interp)
    mode = search_mode(q)
    # Узнанные парсером по пересказу: человек мог ошибиться в детали («эксперт по крови в
    # полиции» при «судмедэксперте» в описании), а тайтл тот. Проверка его не отбрасывает.
    recognized = set(rt.get("recognized", ()))
    rejected = unchecked = 0
    if show_items:
        for hit in retrieval.hits:
            it = hit.item
            if report is None or not report.checked(it.key):
                summary, reasons = build_reasons(it, interp, q.filter_alternatives, q.filters)
                if report is None and not interp.excluded:
                    confirmed.append((it, summary, reasons))
                    continue
                # Пачка не проверена (все модели отказали): обязательное условие не подтверждено —
                # тайтлу не место в основной выдаче. Под «что подтверждено» — только подкреплённое.
                unchecked += 1
                unverified_items.append(it)
                unverified.append(UnverifiedTitle(
                    table=it.table, id=it.id,
                    reasons=[r for r in reasons if r.status == "confirmed" or r.evidence],
                    missing=[f"{_condition_phrase(c)} — проверка по описанию сейчас недоступна" for c in conditions]))
                continue
            checks = report.verdicts[it.key]
            decision = decide(checks, conditions)
            named = (NAMED_BY_TITLE if mode == "title"
                     else NAMED_BY_RETELLING if it.key in recognized else None)
            if named and decision in ("rejected", "unverified"):
                summary, reasons, _ = build_checked_reasons(
                    it, interp, checks, q.filter_alternatives, q.filters, named=named)
                named_picks.append((it, summary, reasons))
                continue
            if decision == "rejected":
                rejected += 1
                continue
            summary, reasons, missing = build_checked_reasons(it, interp, checks, q.filter_alternatives, q.filters)
            if decision == "confirmed":
                confirmed.append((it, summary, reasons))
            elif decision == "unmentioned":
                unmentioned.append((it, summary, reasons))
            else:
                unverified_items.append(it)
                unverified.append(UnverifiedTitle(table=it.table, id=it.id, reasons=reasons, missing=missing))
    picks = [*confirmed, *unmentioned, *named_picks]
    if mode == "identify" and report is not None and clarification is None:
        # Ищут один тайтл: один подтверждён — он и есть ответ; несколько — спросить, какой;
        # ни одного — наводящий вопрос вместо подборки.
        if len(picks) >= 2:
            clarification = choice_clarification([it for it, _, _ in picks])
            picks = picks[:IDENTIFY_CHOICE_LIMIT]
        elif not picks and unverified_items and not (narrowing and narrowing.answers):
            # После ответов на вопросы сужения наводящий вопрос повторял бы их другими словами.
            clarification = guiding_clarification(query_text(ctx), unverified_items[:DEFAULT_K])
        if picks:
            unverified = unverified[:3]
    items = [RankedTitle(table=it.table, id=it.id, rank=rank, reason=summary, reasons=reasons)
             for rank, (it, summary, reasons) in enumerate(picks, start=1)]
    if k is not None:
        items, unverified = items[:k], unverified[:k]
    if clarification is None and mode == "title":
        clarification = title_clarification([h.item for h in retrieval.hits])

    if report is not None:
        assumptions = [CHECKED_ASSUMPTION] if interp.semantic_conditions else []
        if interp.excluded:
            assumptions.append(EXCLUSIONS_ASSUMPTION)
        if interp.preferences:
            assumptions.append(PREFERENCES_ASSUMPTION)
        if report.failed_batches:
            assumptions.append(CHECK_FAILED_ASSUMPTION)
        interp.assumptions = assumptions
    elif unchecked:
        interp.assumptions.append(CHECK_FAILED_ASSUMPTION)
    narrowed_note = narrowing_assumption(narrowing) if narrowing is not None else None
    if narrowed_note:
        interp.assumptions.append(narrowed_note)
    if narrowing is not None and narrowing.remaining == 0:
        empty = NARROWING_EMPTY_REASON.format(pool=narrowing.pool)
    else:
        empty = _empty(interp, rt, items, unverified, show_items, report, rejected)

    timings = rt.get("timings_ms", {})
    trace = SearchTrace(
        intent=q.intent,
        route=q.route,
        route_reason=route_reason(q.route, interp),
        filters_applied=[TraceFilter(field=c.field, label=c.label, value=c.value) for c in interp.hard_filters],
        semantic_conditions=[c.value for c in interp.semantic_conditions],
        candidates_total=catalog_size,
        candidates_after_filter=rt.get("candidates_after_filter", 0),
        semantic_calls=rt.get("semantic_calls", 0) + (report.calls + report.cached if report else 0),
        watch_history_status=rt.get("watch_history_status", "empty"),
        excluded_watched=rt.get("excluded_watched", 0),
        timings_ms=SearchTimings(
            parse_ms=parse_ms,
            retrieval_ms=timings.get("total_ms", timings.get("filter_ms")),
            filter_ms=timings.get("filter_ms"),
            semantic_ms=(timings.get("dense_ms") or 0) + report.latency_ms if report else timings.get("dense_ms"),
            rank_ms=timings.get("rank_ms"),
            total_ms=total_ms,
        ),
        models=SearchModels(
            parser=parsed.model,
            embedding=rt.get("embedding_model"),
            checker=", ".join(report.models) if report and report.models else None,
        ),
        parser_cached=parsed.cached,
        retrieval_method=rt.get("method", "none"),
    )
    return SearchOutcome(
        query=query_text(ctx),
        interpretation=interp,
        clarification=clarification,
        items=items,
        unverified_items=unverified,
        empty_reason=empty,
        narrowing=narrowing,
        trace=trace,
        debug={
            "model": parsed.model, "cached": parsed.cached, "usage": parsed.usage,
            "parser_adjustments": parsed.adjustments, "method": rt.get("method"),
            "dense": rt.get("dense"), "semantic_text": rt.get("semantic_text"),
            "search_query": q.model_dump(exclude_defaults=True),
            "evidence": None if report is None else {
                "models": report.models, "calls": report.calls, "cached": report.cached,
                "failed_batches": report.failed_batches, "downgraded": report.downgraded,
                "rejected": rejected, "unchecked": unchecked, "usage": report.usage,
                "latency_ms": report.latency_ms, "errors": report.errors,
            },
        },
    )


def _empty(
    interp: Interpretation, rt: dict[str, Any], items: list[RankedTitle], unverified: list[UnverifiedTitle],
    show_items: bool, report: CheckReport | None, rejected: int,
) -> str | None:
    if items or not show_items:
        return None
    if unverified and (report is None or not report.verdicts):
        return "Проверка условий по описанию сейчас недоступна. Ниже — тайтлы, близкие по описанию, без проверки."
    if report is not None and (rejected or unverified):
        return checked_empty_reason(interp, len(report.verdicts), len(unverified))
    return empty_reason(interp, rt)
