"""Отбор кандидатов по `SearchQuery`: фильтры каталога → BM25 и плотные векторы → RRF.

Маршрут из парсера:
- `filters` — только фильтры, сортировка по рейтингу Иви, ноль смысловых вызовов;
- `semantic` и `hybrid` — смысловой поиск по пулу, который оставили фильтры
  (у `semantic` пул — весь каталог).

Плотные векторы необязательны: без модели эмбеддингов отбор идёт только по BM25,
и трасса это показывает (`dense: off`).

История просмотров (docs/ivi/06-watch-history.md): `excluded_catalog_keys` профиля
убирается из пула до сортировки и усечения списков, но только для тематической
рекомендации. Поиск конкретного названия (`filters.title`) и `identify` идут по всему
допустимому каталогу, чтобы просмотренное можно было найти и пересмотреть.

Метод по умолчанию — BM25. Замер 05.12.2026 (backend/scripts/retrieval_probe.py, 12 запросов)
не выполнил заранее зафиксированный критерий перехода на RRF; `dense` и `rrf` включаются
явно через `method`.
"""
from __future__ import annotations

import logging
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
from math import log
from pathlib import Path
from typing import Any, Collection, Literal

import numpy as np

from ivi_ml.catalog import CatalogItem, catalog_fingerprint, has_filters, matches, normalize_catalog_text
from ivi_ml.contracts import SearchQuery
from ivi_ml.enrichment import SEARCH_EXTRA_CHARS, SEARCH_EXTRA_WEIGHT, search_extra

logger = logging.getLogger(__name__)

Method = Literal["bm25", "dense", "rrf"]
SearchMode = Literal["recommend", "title", "identify"]
CatalogKey = str | tuple[str, int]  # "movie:123" или ("movie", 123): id без таблицы неоднозначен
RRF_K = 60  # стандартная константа RRF (Cormack et al., 2009)
RRF_DEPTH = 200  # сколько позиций каждого списка участвует в слиянии

# --- токенизация -------------------------------------------------------------------------

_WORD = re.compile(r"[0-9a-zа-я]+")
_STOP = frozenset(
    "и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне "
    "было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него "
    "до вас нибудь опять уж вам ведь там потом себя ничего ей может они тут где есть надо ней для мы "
    "тебя их чем была сам чтоб без будто чего раз тоже себе под будет ж тогда кто этот того потому "
    "этого какой совсем ним здесь этом один почти мой тем чтобы нее сейчас были куда зачем всех "
    "никогда можно при наконец два об другой хоть после над больше тот через эти нас про всего них "
    "какая много разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой "
    "им более всегда конечно всю между фильм фильмы фильма фильме кино сериал сериалы сериала "
    "про где который которая которые".split()
)


@lru_cache(maxsize=1)
def _stemmer():
    import snowballstemmer

    return snowballstemmer.stemmer("russian")


def tokenize(text: str) -> list[str]:
    words = [w for w in _WORD.findall(text.lower().replace("ё", "е")) if w not in _STOP and len(w) > 1]
    return _stemmer().stemWords(words)


# --- BM25 --------------------------------------------------------------------------------

class Bm25Index:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_tokens = [tokenize(d) for d in docs]
        self.doc_sets = [set(t) for t in self.doc_tokens]
        self.lengths = np.array([len(t) for t in self.doc_tokens], dtype=np.float32)
        self.avgdl = float(self.lengths.mean()) if len(docs) else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, toks in enumerate(self.doc_tokens):
            for term, tf in Counter(toks).items():
                self.postings[term].append((i, tf))
        n = len(docs)
        self.idf = {t: log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def scores(self, query: str, pool: np.ndarray) -> np.ndarray:
        """BM25 для всех документов; вне пула — -inf."""
        out = np.zeros(len(self.doc_tokens), dtype=np.float32)
        for term in set(tokenize(query)):
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, tf in self.postings[term]:
                denom = tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.avgdl)
                out[i] += idf * tf * (self.k1 + 1) / denom
        out[~pool] = -np.inf
        return out


# --- плотные векторы ---------------------------------------------------------------------

class Embedder:
    """bge-m3 через transformers: CLS-пулинг и L2-нормировка, как в оригинальной модели."""

    def __init__(self, model_name: str, max_length: int = 256, device: str | None = None):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.model_name = model_name
        self.max_length = max_length
        self._torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModel.from_pretrained(model_name).to(self.device).eval()

    def encode(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        torch = self._torch
        chunks = []
        with torch.inference_mode():
            for start in range(0, len(texts), batch_size):
                batch = self.tokenizer(
                    texts[start:start + batch_size], padding=True, truncation=True,
                    max_length=self.max_length, return_tensors="pt",
                ).to(self.device)
                cls = self.model(**batch).last_hidden_state[:, 0]
                chunks.append(torch.nn.functional.normalize(cls, dim=-1).float().cpu().numpy())
        return np.concatenate(chunks) if chunks else np.zeros((0, 0), dtype=np.float32)


CHUNK_CHARS = 700  # ~1 абзац: одна сцена сюжета не тонет в среднем по всей статье
CHUNK_KINDS = ("plot", "description", "season", "episode", "trivia")
# Схема F2 (docs/ivi/12-external-features.md, раздел 7): при индексе чанков BM25 ищет только по
# описанию Иви — второе поле добавляло +0,013 MRR, ниже порога 0,02, и −2 попадания в P@5.
CHUNKS_EXTRA_WEIGHT = 0.0
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def pack_sentences(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Режет текст по предложениям на куски не длиннее `limit` (длинное предложение — целиком)."""
    out, cur = [], ""
    for sentence in _SENTENCE_END.split(text):
        if cur and len(cur) + len(sentence) > limit:
            out.append(cur)
            cur = ""
        cur = f"{cur} {sentence}".strip()
    return out + ([cur] if cur else [])


def item_chunks(item: CatalogItem) -> list[str]:
    """Тексты для векторов по чанкам: название с описанием Иви и внешние тексты (сюжет, описание,
    сезоны, серии, факты) кусками по `CHUNK_CHARS`. Повторы убраны — на максимум они не влияют."""
    bodies = [f"{item.title}. {item.evidence_text}"]
    bodies += [fr.body for fr in item.fragments if fr.kind in CHUNK_KINDS]
    return list(dict.fromkeys(p for body in bodies for p in pack_sentences(body)))


@dataclass
class ChunkIndex:
    """Векторы чанков и номер позиции каталога, которой принадлежит каждый чанк."""

    vectors: np.ndarray  # (m, d)
    owner: np.ndarray  # (m,) индекс в items

    def __post_init__(self):
        # Умножение в float16 у numpy медленное: держим float32 один раз, а не на каждый запрос.
        self.vectors = np.asarray(self.vectors, dtype=np.float32)
        self.owner = np.asarray(self.owner, dtype=np.int64)
        if len(self.vectors) != len(self.owner):
            raise ValueError("число векторов чанков не совпадает с числом владельцев")

    def item_scores(self, qvec: np.ndarray, n_items: int) -> np.ndarray:
        """Близость тайтла — максимум близости по его чанкам; у тайтла без чанков -inf."""
        out = np.full(n_items, -np.inf, dtype=np.float32)
        np.maximum.at(out, self.owner, self.vectors @ qvec)
        return out


def catalog_chunks(items: list[CatalogItem]) -> tuple[list[str], np.ndarray]:
    """Все чанки каталога подряд и владелец каждого — в порядке `items`."""
    texts: list[str] = []
    owner: list[int] = []
    for i, item in enumerate(items):
        chunks = item_chunks(item)
        texts += chunks
        owner += [i] * len(chunks)
    return texts, np.array(owner, dtype=np.int64)


def load_or_build_chunks(items: list[CatalogItem], embedder: Embedder, index_dir: Path) -> ChunkIndex:
    texts, owner = catalog_chunks(items)
    digest = sha256("\n\0".join(f"{items[o].key}\t{t}" for o, t in zip(owner, texts)).encode()).hexdigest()[:16]
    path = index_dir / f"{embedder.model_name.replace('/', '__')}-chunks-{digest}.npy"
    if path.exists():
        return ChunkIndex(np.load(path), owner)
    started = time.perf_counter()
    vectors = embedder.encode(texts).astype(np.float16)
    index_dir.mkdir(parents=True, exist_ok=True)
    np.save(path, vectors)
    logger.info("эмбеддинги чанков: %d чанков %d позиций за %.0f с → %s",
                len(texts), len(items), time.perf_counter() - started, path)
    return ChunkIndex(vectors, owner)


def load_or_build_vectors(items: list[CatalogItem], embedder: Embedder, index_dir: Path) -> np.ndarray:
    slug = embedder.model_name.replace("/", "__")
    path = index_dir / f"{slug}-{catalog_fingerprint(items)}.npy"
    if path.exists():
        return np.load(path)
    started = time.perf_counter()
    vectors = embedder.encode([it.doc_text() for it in items]).astype(np.float16)
    index_dir.mkdir(parents=True, exist_ok=True)
    np.save(path, vectors)
    logger.info("эмбеддинги каталога: %d позиций за %.0f с → %s", len(items), time.perf_counter() - started, path)
    return vectors


# --- отбор -------------------------------------------------------------------------------

@dataclass
class Hit:
    item: CatalogItem
    score: float
    ranks: dict[str, int] = field(default_factory=dict)  # место в списке каждого метода, с 1


@dataclass
class Retrieval:
    hits: list[Hit]
    trace: dict[str, Any]


def semantic_text(q: SearchQuery, reference_texts: Collection[str] = ()) -> str:
    parts = [*q.required_semantic, *q.persons, *q.preferences, *reference_texts, *q.recognized_titles]
    if q.scene is not None:
        s = q.scene
        parts += [*s.setting, *(x for x in [s.era] if x), *s.characters, *s.actions, *s.objects, *s.quotes]
    return ". ".join(p for p in parts if p)


def search_mode(q: SearchQuery) -> SearchMode:
    """Тематическая рекомендация или поиск конкретного тайтла — от этого зависит история просмотров.

    Название как образец («похожее на „Интерстеллар“») парсер кладёт в references, а не
    в `filters.title`, поэтому `title` здесь означает прямой поиск.
    """
    if q.intent == "identify":
        return "identify"
    if q.filters.title:
        return "title"
    return "recommend"


def _key(key: CatalogKey) -> str:
    return key if isinstance(key, str) else f"{key[0]}:{key[1]}"


def _ranking(scores: np.ndarray, depth: int) -> list[int]:
    finite = np.flatnonzero(np.isfinite(scores))
    order = finite[np.argsort(-scores[finite], kind="stable")]
    return order[:depth].tolist()


class Retriever:
    def __init__(self, items: list[CatalogItem], embedder: Embedder | None = None, index_dir: Path | None = None,
                 *, vectors: np.ndarray | None = None, chunks: ChunkIndex | None = None,
                 chunked: bool = True, extra_chars: int = SEARCH_EXTRA_CHARS,
                 extra_weight: float | None = None):
        """Плотная часть — один из двух индексов: `chunks` (векторы чанков, максимум по тайтлу)
        или `vectors` (один вектор на карточку по `doc_text`, прежняя схема). С `embedder`
        и `index_dir` индекс строится сам: чанки при `chunked=True`, иначе карточки.

        `extra_weight` — вес второго поля BM25 (внешние тексты и факты). По умолчанию
        `CHUNKS_EXTRA_WEIGHT` при индексе чанков (внешние тексты уже ищут векторы) и
        `SEARCH_EXTRA_WEIGHT` без него."""
        self.items = items
        self.index_of = {it.key: i for i, it in enumerate(items)}
        self.items_by_title: dict[str, list[CatalogItem]] = defaultdict(list)
        for item in items:
            self.items_by_title[normalize_catalog_text(item.title)].append(item)
        # BM25 видит и полное описание Иви.
        self.bm25 = Bm25Index([it.search_text() for it in items])
        self.embedder = embedder
        self.vectors = vectors
        self.chunks = chunks
        if vectors is not None and chunks is not None:
            raise ValueError("нужен один плотный индекс: vectors или chunks")
        if embedder is not None and vectors is None and chunks is None:
            if index_dir is None:
                raise ValueError("для плотных векторов нужен index_dir — папка кэша векторов каталога")
            if chunked:
                self.chunks = load_or_build_chunks(items, embedder, index_dir)
            else:
                self.vectors = load_or_build_vectors(items, embedder, index_dir)
        if extra_weight is None:
            extra_weight = CHUNKS_EXTRA_WEIGHT if self.chunks is not None else SEARCH_EXTRA_WEIGHT
        self.extra_weight = extra_weight
        # Внешние тексты и факты — вторым полем со своей нормировкой длины (enrichment.py).
        extras = [search_extra(it, extra_chars) for it in items] if extra_weight else []
        self.bm25_extra = Bm25Index(extras) if any(extras) else None

    @property
    def dense_index(self) -> str:
        """`chunks`, `cards` или `off` — для трассы и выбора метода по умолчанию."""
        return "chunks" if self.chunks is not None else "cards" if self.vectors is not None else "off"

    def dense_scores(self, qvec: np.ndarray) -> np.ndarray:
        if self.chunks is not None:
            return self.chunks.item_scores(qvec, len(self.items))
        return self.vectors.astype(np.float32) @ qvec

    def bm25_scores(self, text: str, pool: np.ndarray) -> np.ndarray:
        """Основное поле плюс взвешенное поле внешних текстов. Исключения (`_excluded`) смотрят
        только основное: в длинном пересказе «насилие» найдётся почти у любого триллера."""
        scores = self.bm25.scores(text, pool)
        if self.bm25_extra is not None and self.extra_weight:
            scores = scores + self.extra_weight * self.bm25_extra.scores(text, pool)
        return scores

    def _pool(self, q: SearchQuery) -> tuple[np.ndarray, bool]:
        """Пул по фильтрам и признак, что фильтры ослаблены ради названного тайтла."""
        pool = np.array([
            matches(it, q.filters) and (
                not q.filter_alternatives or any(matches(it, group) for group in q.filter_alternatives))
            for it in self.items
        ], dtype=bool)
        # Прямой поиск по названию: при точном совпадении подстроки («Небо в алмазах» для «Небо») не нужны.
        if search_mode(q) == "title":
            named = [self.index_of[it.key] for it in self.items_by_title.get(normalize_catalog_text(q.filters.title), ())]
            exact = [i for i in named if pool[i]]
            # «Фильм „Декстер“», а в каталоге он сериал: название весомее перепутанного типа или года.
            relaxed = bool(named) and not exact
            if exact or relaxed:
                pool[:] = False
                pool[exact or named] = True
            return pool, relaxed
        return pool, False

    def _recognized(self, q: SearchQuery) -> list[int]:
        """Карточки тайтлов, узнанных парсером по пересказу, — вне фильтров: тип и год могли перепутать."""
        if search_mode(q) != "identify":
            return []
        found: list[int] = []
        for title in q.recognized_titles:
            for it in self.items_by_title.get(normalize_catalog_text(title), ()):
                if self.index_of[it.key] not in found:
                    found.append(self.index_of[it.key])
        return found

    def _resolve_references(self, q: SearchQuery) -> tuple[set[str], list[str]]:
        keys: set[str] = set()
        texts: list[str] = []
        if not q.references or search_mode(q) != "recommend":
            return keys, texts
        for reference in q.references:
            candidates = [
                item for item in self.items_by_title.get(normalize_catalog_text(reference.title), ())
                if (reference.year is None or item.year == reference.year)
                and (reference.content_type is None or item.table == reference.content_type)
            ]
            keys.update(item.key for item in candidates)
            # Без единственной карточки не подмешиваем описание произвольного тёзки.
            texts.append(candidates[0].doc_text() if len(candidates) == 1 else reference.title)
        return keys, list(dict.fromkeys(texts))

    def _exclude_watched(
        self, q: SearchQuery, pool: np.ndarray, keys: Collection[CatalogKey] | None, unavailable: bool,
    ) -> tuple[str, int]:
        """Статус истории для трассы и число просмотренных позиций, убранных из пула."""
        if unavailable:
            return "unavailable", 0
        if not keys:
            return "empty", 0
        if search_mode(q) != "recommend":
            return "skipped", 0
        removed = 0
        for key in keys:
            i = self.index_of.get(_key(key))
            if i is not None and pool[i]:
                pool[i] = False
                removed += 1
        return "applied", removed

    def _excluded(self, q: SearchQuery, pool: np.ndarray) -> int:
        """Убирает из пула позиции, где встречаются все основы исключённой фразы (жанр «Ужасы» тоже)."""
        removed = 0
        for phrase in q.excluded_semantic:
            stems = set(tokenize(phrase))
            if not stems:
                continue
            for i in np.flatnonzero(pool):
                if stems <= self.bm25.doc_sets[i]:
                    pool[i] = False
                    removed += 1
        return removed

    def search(
        self, q: SearchQuery, k: int = 50, method: Method = "bm25", *,
        excluded_catalog_keys: Collection[CatalogKey] | None = None,
        watch_history_unavailable: bool = False,
        apply_lexical_exclusions: bool = True,
    ) -> Retrieval:
        """`excluded_catalog_keys` — просмотренное профилем; None или пусто — истории нет.

        `watch_history_unavailable` — историю авторизованного профиля получить не удалось:
        выдача базовая, а трасса отличает этот случай от пустой истории.

        `apply_lexical_exclusions` — эвристика для прямых вызовов отбора. Сервис поиска
        передаёт смысловые исключения проверке по описаниям.
        """
        started = time.perf_counter()
        timings: dict[str, int] = {}
        pool, relaxed = (self._pool(q) if has_filters(q.filters) or q.filter_alternatives
                         else (np.ones(len(self.items), dtype=bool), False))
        trace: dict[str, Any] = {
            "intent": q.intent, "route": q.route,
            "candidates_after_filter": int(pool.sum()), "semantic_calls": 0,
            "dense": "off" if self.dense_index == "off" else "on",
        }
        if self.dense_index != "off":
            trace["dense_index"] = self.dense_index
        if relaxed:
            trace["filters_relaxed_for_title"] = True
        # До сортировки и усечения: просмотренное не занимает места в списках BM25, векторов и RRF.
        trace["watch_history_status"], trace["excluded_watched"] = self._exclude_watched(
            q, pool, excluded_catalog_keys, watch_history_unavailable)
        reference_keys, reference_texts = self._resolve_references(q)
        reference_indices = [self.index_of[key] for key in reference_keys]
        pool[reference_indices] = False
        trace["excluded"] = self._excluded(q, pool) if apply_lexical_exclusions else 0
        timings["filter_ms"] = round((time.perf_counter() - started) * 1000)

        text = semantic_text(q, reference_texts)
        if q.route == "filters" or not text:
            idx = np.flatnonzero(pool)
            idx = sorted(idx, key=lambda i: -(self.items[i].rating or 0))[:k]
            trace["method"] = "rating"
            trace["timings_ms"] = timings
            return Retrieval([Hit(self.items[i], self.items[i].rating or 0.0) for i in idx], trace)

        rankings: dict[str, list[int]] = {}
        t0 = time.perf_counter()
        if method in ("bm25", "rrf"):
            scores = self.bm25_scores(text, pool)
            scores[scores <= 0] = -np.inf  # без общих основ с запросом — не совпадение, а шум для RRF
            rankings["bm25"] = _ranking(scores, RRF_DEPTH)
        timings["bm25_ms"] = round((time.perf_counter() - t0) * 1000)
        if method in ("dense", "rrf") and self.dense_index != "off":
            t0 = time.perf_counter()
            qvec = self.embedder.encode([text])[0]
            sims = self.dense_scores(qvec)
            sims[~pool] = -np.inf
            rankings["dense"] = _ranking(sims, RRF_DEPTH)
            trace["semantic_calls"] = 1
            trace["embedding_model"] = self.embedder.model_name
            timings["dense_ms"] = round((time.perf_counter() - t0) * 1000)

        t0 = time.perf_counter()
        fused: dict[int, float] = defaultdict(float)
        ranks: dict[int, dict[str, int]] = defaultdict(dict)
        for name, order in rankings.items():
            for r, i in enumerate(order, start=1):
                fused[i] += 1.0 / (RRF_K + r)
                ranks[i][name] = r
        best = sorted(fused, key=lambda i: (-fused[i], -(self.items[i].rating or 0)))
        if search_mode(q) == "title":
            # Пул — тайтлы с названным именем: каждый из них ответ, даже без общих слов с описанием.
            rest = sorted((i for i in np.flatnonzero(pool) if i not in fused),
                          key=lambda i: -(self.items[i].rating or 0))
            best = [*best, *(int(i) for i in rest)]
        recognized = self._recognized(q)
        for i in recognized:
            ranks[i]["recognized"] = 1
        best = [*recognized, *(i for i in best if i not in recognized)][:k]
        if recognized:
            trace["recognized"] = [self.items[i].key for i in recognized]
        timings["rank_ms"] = round((time.perf_counter() - t0) * 1000)
        trace["method"] = "+".join(rankings) or "none"
        trace["semantic_text"] = text
        timings["total_ms"] = round((time.perf_counter() - started) * 1000)
        trace["timings_ms"] = timings
        return Retrieval([Hit(self.items[i], fused[i], ranks[i]) for i in best], trace)
