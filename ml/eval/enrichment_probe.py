"""Замер внешних текстов и фактов в BM25: качество, скорость, размер карточки проверки.

    python eval/enrichment_probe.py --titles <дамп>/titles.jsonl --enrichment <папка rag_chunks+facts> [--limits 0 1500 3000 6000]

Каталог — строки titles.jsonl ML-дампа (как в базе: синопсис + полное описание Иви), обогащение —
`load_enrichment_dir`. Без базы и без LLM: замеряется только BM25, как на стенде (векторы там выключены).

1. Узнавание по пересказу (known-item-queries.json, 45 запросов, написаны до чтения внешних текстов):
   ранг нужного тайтла среди всего каталога → MRR, Recall@1/10/50.
2. 12 размеченных запросов (retrieval-queries.json, разбор заморожен; retrieval-labels.json):
   P@5 по размеченным позициям и число неразмеченных в топ-5 — они не считаются промахом.
3. Скорость: сборка индекса, медиана и p95 одного запроса BM25; длина документа; длина
   карточки проверки (`evidence_body`) у топ-20 — это входные токены LLM.

Критерий (зафиксирован 06.12.2026 до прогона): лимит добавки принимается, если MRR узнавания
растёт, суммарное P@5 размеченных падает не больше чем на одно попадание, медиана BM25 растёт
меньше чем на 20 мс.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))

from ivi_ml.catalog import load_catalog  # noqa: E402
from ivi_ml.contracts import SearchQuery  # noqa: E402
from ivi_ml.enrichment import evidence_body, load_enrichment_dir, search_extra  # noqa: E402
from ivi_ml.retrieval import Retriever, semantic_text, tokenize  # noqa: E402
from ivi_ml.vocab import load_vocab  # noqa: E402

EVAL = ML / "eval"


def load_items(titles: Path):
    rows = [json.loads(line) for line in titles.open(encoding="utf-8") if line.strip()]
    items = load_catalog([SimpleNamespace(content_type=r["table"], **{k: r.get(k) for k in (
        "id", "title", "synopsis", "years", "genres", "categories", "age_restriction", "origin_country",
        "ivi_rating", "poster")}) for r in rows], load_vocab())
    desc = {f"{r['table']}:{r['id']}": r.get("description") or "" for r in rows}
    return [replace(it, description=desc[it.key]) for it in items]


def known_item(retriever: Retriever, queries) -> tuple[dict, list[float], list[dict]]:
    items = retriever.items
    ranks, times, rows = [], [], []
    for entry in queries:
        t0 = time.perf_counter()
        scores = retriever.bm25_scores(entry["q"], np.ones(len(items), dtype=bool))
        order = np.argsort(-scores, kind="stable")
        times.append((time.perf_counter() - t0) * 1000)
        targets = set(entry["target"])
        rank = next((r + 1 for r, i in enumerate(order[:1000]) if items[i].key in targets and scores[i] > 0), None)
        ranks.append(rank)
        rows.append({"q": entry["q"], "rank": rank})
    n = len(ranks)
    return {
        "MRR": round(sum(1 / r for r in ranks if r) / n, 3),
        "R@1": round(sum(1 for r in ranks if r and r <= 1) / n, 3),
        "R@10": round(sum(1 for r in ranks if r and r <= 10) / n, 3),
        "R@50": round(sum(1 for r in ranks if r and r <= 50) / n, 3),
    }, times, rows


def labeled(retriever: Retriever, k: int = 5) -> tuple[dict, list[float], list]:
    parsed = json.loads((EVAL / "retrieval-queries.json").read_text(encoding="utf-8"))
    labels = json.loads((EVAL / "retrieval-labels.json").read_text(encoding="utf-8"))
    hits = unlabeled = 0
    times, tops = [], []
    for text, entry in parsed.items():
        q = SearchQuery.model_validate(entry["query"])
        t0 = time.perf_counter()
        r = retriever.search(q, k=20, method="bm25")
        times.append((time.perf_counter() - t0) * 1000)
        keys = [h.item.key for h in r.hits[:k]]
        lab = labels.get(text, {})
        hits += sum(lab.get(key, 0) for key in keys)
        unlabeled += sum(key not in lab for key in keys)
        tops.append((text, q, [h.item for h in r.hits[:20]]))
    return {"P@5_hits": hits, "P@5": round(hits / (k * len(parsed)), 3), "unlabeled@5": unlabeled}, times, tops


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--titles", type=Path, required=True)
    ap.add_argument("--enrichment", type=Path, required=True)
    ap.add_argument("--configs", nargs="+", default=["0:0", "1500:0.5", "3000:0.3", "3000:0.5", "6000:0.5"],
                    help="лимит_символов:вес второго поля; 0:0 — без обогащения")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--pool", type=Path, help="куда выписать неразмеченные позиции топ-5 для слепой разметки")
    args = ap.parse_args()

    items = load_enrichment_dir(load_items(args.titles), args.enrichment)
    queries = json.loads((EVAL / "known-item-queries.json").read_text(encoding="utf-8"))["queries"]
    report = {"titles": len(items), "with_enrichment": sum(bool(it.fragments or it.features) for it in items),
              "runs": {}}
    unlabeled_pool: dict[str, set[str]] = {}
    labels = json.loads((EVAL / "retrieval-labels.json").read_text(encoding="utf-8"))
    for cfg in args.configs:
        limit, weight = int(cfg.split(":")[0]), float(cfg.split(":")[1])
        t0 = time.perf_counter()
        retriever = Retriever(items, extra_chars=limit, extra_weight=weight)
        build_s = time.perf_counter() - t0
        ki, ki_times, ki_rows = known_item(retriever, queries)
        lab, lab_times, tops = labeled(retriever)
        for text, _, top in tops:
            for it in top[:5]:
                if it.key not in labels.get(text, {}):
                    unlabeled_pool.setdefault(text, set()).add(it.key)
        cards = [len(evidence_body(it, semantic_text(q))) if limit else len(f"Описание: {it.evidence_text}")
                 for _, q, top in tops for it in top]
        all_times = ki_times + lab_times
        r = report["runs"][cfg] = {
            "known_item": ki, "labeled": lab,
            "bm25_build_s": round(build_s, 2),
            "query_ms_p50": round(statistics.median(all_times), 1),
            "query_ms_p95": round(sorted(all_times)[int(0.95 * len(all_times)) - 1], 1),
            "extra_tokens_mean": round(statistics.mean(len(tokenize(search_extra(it, limit))) for it in items)) if limit else 0,
            "card_chars_mean": round(statistics.mean(cards)), "card_chars_max": max(cards),
            "known_item_ranks": ki_rows,
        }
        print(f"{cfg:>9}: {ki} | {lab} | build {r['bm25_build_s']} s | "
              f"query p50 {r['query_ms_p50']} ms p95 {r['query_ms_p95']} ms | "
              f"extra {r['extra_tokens_mean']} tok | card {r['card_chars_mean']}/{r['card_chars_max']} chars", flush=True)
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.pool:
        by_key = {it.key: it for it in items}
        args.pool.write_text(json.dumps({text: {k: f"{by_key[k].title}. {by_key[k].evidence_text}"
                                                for k in sorted(keys, key=lambda k: hash(k) % 997)}
                                         for text, keys in unlabeled_pool.items()}, ensure_ascii=False, indent=1),
                             encoding="utf-8")


if __name__ == "__main__":
    main()
