"""Сравнение архитектур отбора под внешнюю разметку. Запуск (окружение ML без torch):

    python eval/arch/compare.py <titles.jsonl> <merged/out> <папка из prep/encode> [префиксы вариантов]

Критерий (зафиксирован 06.12.2026 до прогона): вариант лучше B (BM25 в два поля, PR #44), если
MRR узнавания выше хотя бы на 0,02 (один запрос из 45 на первом месте = 0,022) и суммарное P@5
размеченных не ниже B больше чем на одно попадание. Неразмеченные в топ-5 — не промах, а повод
разметить вслепую. При равенстве выбирается вариант дешевле по задержке и инфраструктуре.
"""
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # eval/
sys.path.insert(0, str(HERE.parents[1]))  # ml/
from enrichment_probe import EVAL, load_items  # noqa: E402
from ivi_ml.contracts import SearchQuery  # noqa: E402
from ivi_ml.enrichment import SEARCH_FEATURES, SEARCH_KINDS, _ordered, _values, load_enrichment_dir  # noqa: E402
from ivi_ml.retrieval import RRF_DEPTH, RRF_K, Bm25Index, Retriever, _ranking  # noqa: E402

titles, enrich, data = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
items = load_enrichment_dir(load_items(titles), enrich)
index_of = {it.key: i for i, it in enumerate(items)}
n = len(items)


def jl(name):
    return [json.loads(line) for line in (data / f"{name}.jsonl").open(encoding="utf-8")]


docs_vec = np.load(data / "docs.npy").astype(np.float32)
chunks = jl("chunks")
chunk_vec = np.load(data / "chunks.npy").astype(np.float32)
chunk_item = np.array([index_of[c["key"]] for c in chunks])
ext = np.array([c["kind"] != "ivi" for c in chunks])
frags = jl("frags")
frag_vec = np.load(data / "frags.npy").astype(np.float32)
frag_item = np.array([index_of[c["key"]] for c in frags])
qvec = {q["text"]: v for q, v in zip(jl("queries"), np.load(data / "queries.npy").astype(np.float32))}


def per_item_max(chunk_scores, mask, owner=None):
    owner = chunk_item if owner is None else owner
    out = np.full(n, -np.inf, dtype=np.float32)
    np.maximum.at(out, owner[mask], chunk_scores[mask])
    return out


class ChunkVectors:
    """Подмена self.vectors: `vectors.astype(f) @ q` даёт максимум близости по чанкам тайтла."""

    def __init__(self, mask, vecs=None, owner=None):
        self.mask = mask
        self.vecs = chunk_vec if vecs is None else vecs
        self.owner = owner

    def astype(self, _):
        return self

    def __matmul__(self, q):
        return per_item_max(self.vecs @ q, self.mask, self.owner)


class Lookup:
    model_name = "BAAI/bge-m3 (precomputed)"

    def encode(self, texts):
        return np.stack([qvec[t] for t in texts])


class ChunkBm25(Retriever):
    """D: основа + вес × лучший внешний чанк (чанки ~700 симв. по предложениям)."""

    def __init__(self, items, weight):
        super().__init__(items, extra_chars=0, extra_weight=0)
        self.w = weight
        self.cidx = Bm25Index([c["text"] for c in chunks])

    def bm25_scores(self, text, pool):
        s = self.bm25.scores(text, pool)
        cs = self.cidx.scores(text, pool[chunk_item])
        best = per_item_max(np.where(np.isfinite(cs), cs, -np.inf), ext & pool[chunk_item])
        return s + self.w * np.where(np.isfinite(best) & (best > 0), best, 0)


class Bm25F(Retriever):
    """E: основа + w_t × внешние тексты + w_f × значения фактов — раздельные поля."""

    def __init__(self, items, wt, wf, chars=3000):
        super().__init__(items, extra_chars=0, extra_weight=0)
        self.wt, self.wf = wt, wf
        texts, facts = [], []
        for it in items:
            facts.append(" ".join(v for name in SEARCH_FEATURES for v in _values(it.features, name)))
            budget, parts = chars, []
            for fr in _ordered(it.fragments, SEARCH_KINDS):
                if budget <= 0:
                    break
                parts.append(fr.body[:budget])
                budget -= len(parts[-1])
            texts.append(" ".join(parts))
        self.ft, self.ff = Bm25Index(texts), Bm25Index(facts)

    def bm25_scores(self, text, pool):
        return self.bm25.scores(text, pool) + self.wt * self.ft.scores(text, pool) + self.wf * self.ff.scores(text, pool)


def with_dense(r: Retriever, vectors) -> Retriever:
    r.embedder, r.vectors = Lookup(), vectors
    return r


def known_item(r: Retriever, method: str, queries):
    """Повтор слияния из Retriever.search без фильтров: BM25 (>0) и/или векторы → RRF."""
    ranks, times = [], []
    allpool = np.ones(n, dtype=bool)
    for e in queries:
        t0 = time.perf_counter()
        lists = {}
        if method in ("bm25", "rrf"):
            s = r.bm25_scores(e["q"], allpool)
            s[s <= 0] = -np.inf
            lists["bm25"] = _ranking(s, RRF_DEPTH)
        if method in ("dense", "rrf"):
            lists["dense"] = _ranking(r.vectors.astype(np.float32) @ qvec[e["q"]], RRF_DEPTH)
        fused = defaultdict(float)
        for order in lists.values():
            for k, i in enumerate(order, start=1):
                fused[i] += 1 / (RRF_K + k)
        best = sorted(fused, key=lambda i: -fused[i])
        times.append((time.perf_counter() - t0) * 1000)
        tg = set(e["target"])
        ranks.append(next((k + 1 for k, i in enumerate(best) if items[i].key in tg), None))
    m = len(ranks)
    return {"MRR": round(sum(1 / x for x in ranks if x) / m, 3),
            "R@1": round(sum(1 for x in ranks if x and x <= 1) / m, 3),
            "R@10": round(sum(1 for x in ranks if x and x <= 10) / m, 3),
            "miss@200": sum(1 for x in ranks if not x)}, times, ranks


def labeled(r, method, k=5):
    parsed = json.loads((EVAL / "retrieval-queries.json").read_text(encoding="utf-8"))
    labels = json.loads((EVAL / "retrieval-labels.json").read_text(encoding="utf-8"))
    hits = unl = 0
    times, tops = [], []
    for text, entry in parsed.items():
        q = SearchQuery.model_validate(entry["query"])
        t0 = time.perf_counter()
        res = r.search(q, k=20, method=method)
        times.append((time.perf_counter() - t0) * 1000)
        keys = [h.item.key for h in res.hits[:k]]
        lab = labels.get(text, {})
        hits += sum(lab.get(x, 0) for x in keys)
        unl += sum(x not in lab for x in keys)
        tops.append((text, q, [h.item for h in res.hits[:20]]))
    return {"P@5_hits": hits, "unlabeled@5": unl}, times, tops


queries = json.loads((EVAL / "known-item-queries.json").read_text(encoding="utf-8"))["queries"]
whole = ChunkVectors(np.ones(len(frags), bool), frag_vec, frag_item)
ru_chunks = ChunkVectors(np.array([c["lang"] != "en" for c in chunks]))
ivi_chunks = ChunkVectors(~ext)
docs_only, all_chunks, ext_chunks = docs_vec, ChunkVectors(np.ones(len(chunks), bool)), ChunkVectors(ext)
variants = {
    "A  BM25 описание Иви (стенд)": (lambda: Retriever(items, extra_chars=0, extra_weight=0), "bm25"),
    "AF A + поле значений фактов ×0.5": (lambda: Retriever(items, extra_chars=0), "bm25"),
    "B  BM25 2 поля 3000:0.5 (PR)": (lambda: Retriever(items), "bm25"),
    "B6 BM25 2 поля 6000:0.5": (lambda: Retriever(items, extra_chars=6000), "bm25"),
    "D  BM25 + лучший чанк ×0.5": (lambda: ChunkBm25(items, 0.5), "bm25"),
    "D3 BM25 + лучший чанк ×0.3": (lambda: ChunkBm25(items, 0.3), "bm25"),
    "E  BM25F тексты .4 факты .6": (lambda: Bm25F(items, 0.4, 0.6), "bm25"),
    "E2 BM25F тексты .5 факты .3": (lambda: Bm25F(items, 0.5, 0.3), "bm25"),
    "V1 вектор doc_text": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), docs_only), "dense"),
    "V2 вектор max по чанкам": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), all_chunks), "dense"),
    "F0 эксперт на стенде: A+V1 RRF": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), docs_only), "rrf"),
    "F1 B + V1 RRF": (lambda: with_dense(Retriever(items), docs_only), "rrf"),
    "F2 эксперт полный: A+V2 RRF": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), all_chunks), "rrf"),
    "V3 вектор max по целым фрагментам": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), whole), "dense"),
    "F5 A + V3 RRF": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), whole), "rrf"),
    "F6 A + V2 без английских чанков RRF": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), ru_chunks), "rrf"),
    "F7 A + V2 только чанки Иви RRF": (lambda: with_dense(Retriever(items, extra_chars=0, extra_weight=0), ivi_chunks), "rrf"),
    "F8 AF + V2 RRF": (lambda: with_dense(Retriever(items, extra_chars=0), all_chunks), "rrf"),
    "F3 B + V2 RRF": (lambda: with_dense(Retriever(items), all_chunks), "rrf"),
    "F4 B + вектор внешних чанков RRF": (lambda: with_dense(Retriever(items), ext_chunks), "rrf"),
}
only = sys.argv[4:] or None
report = {}
for name, (make, method) in variants.items():
    if only and not any(name.startswith(o + " ") for o in only):
        continue
    t0 = time.perf_counter()
    r = make()
    build = time.perf_counter() - t0
    ki, t_ki, ranks = known_item(r, method, queries)
    lab, t_lab, tops = labeled(r, method=method)
    report[name] = {"known_item": ki, "labeled": lab, "ranks": ranks,
                    "top5": {text: [h.key for h in top[:5]] for text, _, top in tops}}
    tt = t_ki + t_lab
    print(f"{name:<34} {ki} | P@5 {lab['P@5_hits']} unl {lab['unlabeled@5']} | build {build:.0f}s "
          f"p50 {statistics.median(tt):.1f} ms", flush=True)
(data / "compare.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
