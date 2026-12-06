"""Внешние тексты и факты карточки: Википедия, Кинопоиск, Wikidata, TVmaze, IMDb, цвет кадров.

Контракт полей — docs/ivi/12-external-features.md. ML не знает о базе: `attach_enrichment`
принимает строки в формате ML-дампа (`rag_chunks.jsonl` → фрагменты, `facts.jsonl` → факты)
из любого хранилища; бэкенд читает их из `content_fragments` и `content_evidence`.

Куда идут данные:
- BM25 — второе поле (`search_extra`): значения фактов о сюжете и людях и русские тексты,
  не длиннее `SEARCH_EXTRA_CHARS` на тайтл. Его оценка прибавляется к оценке основного поля
  с весом `SEARCH_EXTRA_WEIGHT`: в одном документе длинная статья размывала совпадения
  в описании Иви (нормировка BM25 по длине), и «Папины дочки» уходили с 3-го места на 10-е;
- проверка условий (`evidence_body`) — строки фактов и предложения сюжета, ближайшие
  к проверяемым условиям, не длиннее `EVIDENCE_EXTRA_CHARS`: цитату можно взять и оттуда;
- источник цитаты для причины (`locate_quote`) — заголовок и ссылка на страницу источника.

Английские тексты (enwiki, TVmaze, IMDb) в BM25 не идут: стемминг русский, а запросы на русском.
Их ищут векторы чанков (`retrieval.ChunkIndex`, схема F2).
Спойлерные факты Кинопоиска (`trivia_spoiler`) ищутся, но в карточку и цитаты не попадают.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ivi_ml.catalog import CatalogItem

# Длина второго поля BM25 и добавки к карточке проверки, символов, и вес второго поля.
# Подобраны замером (docs/ivi/12-external-features.md, раздел «Замер»).
SEARCH_EXTRA_CHARS = 3000
SEARCH_EXTRA_WEIGHT = 0.5
EVIDENCE_EXTRA_CHARS = 1200

# Тексты для BM25 и карточки — по убыванию ценности. Остальные виды (episode и др.) хранятся,
# но в поиск не идут, пока не замерены.
SEARCH_KINDS = ("plot", "description", "season", "trivia", "slogan", "trivia_spoiler")
CARD_KINDS = ("plot", "description", "season", "trivia")

# Факты, значения которых ищутся BM25: о сюжете и о людях. Место съёмок не берём —
# «снимали в Праге» не значит «действие в Праге».
SEARCH_FEATURES = (
    "narrative_location", "narrative_period", "theme", "narrative_motif", "based_on", "character",
    "actor", "director", "wikidata_genre", "part_of_series", "fictional_universe",
)
# Строки «Факты» в карточке проверки: признак → (подпись, сколько значений показать).
CARD_FEATURES = {
    "narrative_location": ("Место действия", 6),
    "narrative_period": ("Время действия", 4),
    "theme": ("Тема", 6),
    "narrative_motif": ("Мотивы сюжета", 6),
    "based_on": ("Основан на", 3),
    "character": ("Персонажи", 12),
    "actor": ("Актёры", 10),
    "director": ("Режиссёр", 3),
    "cinematographer": ("Оператор-постановщик", 2),
    "film_color": ("Цвет изображения", 2),
    "color_palette": ("Гамма кадров", 5),
}
COLOR_WORDS = {"dark": "тёмная", "bright": "светлая", "warm": "тёплая", "cool": "холодная", "vivid": "яркая",
               "muted": "приглушённая", "high_contrast": "контрастная", "monochrome": "почти монохромная"}

_SOURCES = (  # подстрока адреса → название источника для человека
    ("ru.wikipedia.org", "Википедия"), ("en.wikipedia.org", "Википедия (англ.)"),
    ("wikidata.org", "Wikidata"), ("kinopoisk", "Кинопоиск"), ("tvmaze.com", "TVmaze"), ("imdb.com", "IMDb"),
    ("ivi.ru", "Иви"),
)
_KIND_LABELS = {"plot": "сюжет", "description": "описание", "season": "сезон", "trivia": "факты о съёмках",
                "slogan": "слоган", "episode": "серия"}
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")


def source_title(url: str | None) -> str:
    return next((name for part, name in _SOURCES if url and part in url), "Справочные данные")


def detect_lang(text: str) -> str:
    low = text.lower()
    return "ru" if len(re.findall(r"[а-яё]", low)) >= len(re.findall(r"[a-z]", low)) else "en"


@dataclass(frozen=True)
class Fragment:
    """Текст о тайтле: сюжет, описание, сезон, факт о съёмках, слоган, серия."""

    kind: str
    part_key: str
    body: str
    source_url: str | None = None
    lang: str = "ru"

    @property
    def title(self) -> str:
        return f"{source_title(self.source_url)}: {_KIND_LABELS.get(self.kind, self.kind)}"


@dataclass(frozen=True)
class Feature:
    """Факт о тайтле: признак, значение и строка-основание с источником."""

    feature: str
    value: str
    evidence: str
    source_url: str | None = None
    actor: str | None = None  # для character: кто играет


def _get(row: Any, name: str, default: Any = None) -> Any:
    return row.get(name, default) if isinstance(row, Mapping) else getattr(row, name, default)


def attach_enrichment(
    items: list[CatalogItem], fragments: Iterable[Any] = (), facts: Iterable[Any] = (),
) -> list[CatalogItem]:
    """Строки rag_chunks / facts (словари или объекты с теми же полями) → позиции с обогащением.

    Описание Иви (`kind=description`, `part_key=elisey|ivi`) сюда не входит: оно уже в
    `CatalogItem.description`. Повторы одного текста или факта схлопываются.
    """
    texts: dict[str, dict[tuple, Fragment]] = defaultdict(dict)
    for row in fragments:
        kind, part, body = _get(row, "kind"), str(_get(row, "part_key") or ""), (_get(row, "body") or "").strip()
        if not body or (kind == "description" and part in ("elisey", "ivi")):
            continue
        key = f"{_get(row, 'table')}:{int(_get(row, 'id'))}"
        texts[key].setdefault((kind, part), Fragment(kind, part, body, _get(row, "source_url"),
                                                     _get(row, "lang") or detect_lang(body)))
    feats: dict[str, dict[tuple, Feature]] = defaultdict(dict)
    for row in facts:
        value = str(_get(row, "value") or "").strip()
        if not value:
            continue
        key = f"{_get(row, 'table')}:{int(_get(row, 'id'))}"
        name = _get(row, "feature")
        feats[key].setdefault((name, value.lower().replace("ё", "е")), Feature(
            name, value, _get(row, "evidence") or value, _get(row, "source_url") or _get(row, "url"),
            _get(row, "actor")))
    out = []
    for it in items:
        if it.key in texts or it.key in feats:
            it = replace(it, fragments=tuple(texts.get(it.key, {}).values()),
                         features=tuple(feats.get(it.key, {}).values()))
        out.append(it)
    return out


def load_enrichment_dir(items: list[CatalogItem], path: Path) -> list[CatalogItem]:
    """Обогащение из папки дампа (rag_chunks.jsonl, facts.jsonl) — для замеров без базы."""
    def rows(name: str):
        p = path / name
        if p.exists():
            with p.open(encoding="utf-8") as f:
                yield from (json.loads(line) for line in f if line.strip())
    return attach_enrichment(items, rows("rag_chunks.jsonl"), rows("facts.jsonl"))


def _ordered(fragments: Iterable[Fragment], kinds: tuple[str, ...]) -> list[Fragment]:
    ru = [f for f in fragments if f.lang == "ru" and f.kind in kinds]
    return sorted(ru, key=lambda f: (kinds.index(f.kind), f.part_key))


def _values(features: Iterable[Feature], name: str) -> list[str]:
    return list(dict.fromkeys(f.value for f in features if f.feature == name))


def search_extra(item: CatalogItem, max_chars: int = SEARCH_EXTRA_CHARS) -> str:
    """Добавка к тексту BM25: значения фактов целиком, затем русские тексты до `max_chars`."""
    if not item.fragments and not item.features:
        return ""
    facts = " ".join(v for name in SEARCH_FEATURES for v in _values(item.features, name))
    budget, parts = max_chars, []
    for frag in _ordered(item.fragments, SEARCH_KINDS):
        if budget <= 0:
            break
        parts.append(frag.body[:budget])
        budget -= len(parts[-1])
    return f"{facts} {' '.join(parts)}".strip()


def fact_lines(item: CatalogItem) -> list[str]:
    """Строки «Факты» карточки проверки. Цвет кадров — только если посчитан по кадрам фильма."""
    lines = []
    for name, (label, limit) in CARD_FEATURES.items():
        feats = [f for f in item.features if f.feature == name]
        if name == "color_palette":
            feats = [f for f in feats if "кадры фильма" in f.evidence]
        if not feats:
            continue
        if name == "character":
            values = [f"{f.value} ({f.actor})" if f.actor else f.value for f in feats]
        elif name == "color_palette":
            values = [COLOR_WORDS.get(f.value, f.value) for f in feats]
        else:
            values = [f.value for f in feats]
        values = list(dict.fromkeys(values))[:limit]
        lines.append(f"{label} ({source_title(feats[0].source_url)}): {', '.join(values)}")
    return lines


def passages(item: CatalogItem, focus: str, max_chars: int = EVIDENCE_EXTRA_CHARS) -> list[tuple[Fragment, str]]:
    """Предложения русских текстов для карточки проверки, не длиннее `max_chars`.

    Первыми — предложения с общими с условиями основами слов, остаток лимита — по порядку
    текстов (сюжет раньше описания), так что короткий сюжет попадает целиком: совпадение
    по основам не ловит синонимы («слежка» и «следит»). Порядок предложений в выдаче — как в тексте.
    """
    from ivi_ml.retrieval import tokenize

    frags = _ordered(item.fragments, CARD_KINDS)
    if not frags or max_chars <= 0:
        return []
    stems = set(tokenize(focus))
    ranked = []
    for fi, frag in enumerate(frags):
        for si, sent in enumerate(s for s in _SENTENCE.split(frag.body) if s.strip()):
            overlap = len(stems & set(tokenize(sent))) if stems else 0
            ranked.append((-overlap, fi, si, sent))
    by_frag: dict[int, list[tuple[int, str]]] = defaultdict(list)
    used = 0
    for _, fi, si, sent in sorted(ranked):
        if used + len(sent) > max_chars:
            continue
        by_frag[fi].append((si, sent))
        used += len(sent) + 1
    if not by_frag:  # первое же предложение длиннее лимита — обрезаем его по слову
        return [(frags[0], frags[0].body[:max_chars].rsplit(" ", 1)[0])]
    return [(frags[fi], _join(sorted(by_frag[fi]))) for fi in sorted(by_frag)]


def _join(sentences: list[tuple[int, str]]) -> str:
    """Соседние предложения — через пробел, пропуск между ними — через « … »."""
    out, prev = "", None
    for si, sent in sentences:
        out += sent if prev is None else (" " if si == prev + 1 else " … ") + sent
        prev = si
    return out


def evidence_body(item: CatalogItem, focus: str = "") -> str:
    """Всё, откуда модель может цитировать: описание Иви, факты, фрагменты сюжета."""
    lines = [f"Описание: {item.evidence_text.strip()}" if item.evidence_text.strip() else "Описание: нет"]
    facts = fact_lines(item)
    if facts:
        lines += ["Факты:", *(f"- {line}" for line in facts)]
    for frag, text in passages(item, focus):
        lines.append(f"Сюжет ({frag.title}): {text}")
    return "\n".join(lines)


def locate_quote(item: CatalogItem, quote: str) -> tuple[str, str | None] | None:
    """Источник цитаты не из описания Иви: (название, ссылка) или None, если не нашли."""
    from ivi_ml.evidence import normalize_quote

    pieces = [normalize_quote(p) for p in re.split(r"\.{3}|…", quote)]
    pieces = [p for p in pieces if p]
    if not pieces:
        return None

    def contains(text: str) -> bool:
        hay = normalize_quote(text)
        return all(p in hay for p in pieces)

    for line in fact_lines(item):
        if contains(line):
            name = line.split(" (", 1)[0]
            feat = next((f for f in item.features if CARD_FEATURES.get(f.feature, ("",))[0] == name), None)
            return f"{source_title(feat.source_url if feat else None)}: {name.lower()}", feat.source_url if feat else None
    for frag in item.fragments:
        if frag.kind != "trivia_spoiler" and contains(frag.body):
            return frag.title, frag.source_url
    return None
