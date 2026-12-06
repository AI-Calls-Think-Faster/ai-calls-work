"""Measure search startup and candidate retrieval on the loaded PostgreSQL catalog."""
import argparse
import json
import logging
import math
import resource
import sys
from pathlib import Path
from time import perf_counter

from ivi_ml.contracts import SearchFilters, SearchQuery
from ivi_ml.retrieval import Retriever

from src.core.config import get_settings
from src.web.lifespans import create_text_search


def measure_queries(retriever: Retriever, queries: list[dict]) -> dict:
    if not queries:
        raise ValueError("Для расчёта p95 нужен непустой список queries")
    durations = []
    rows = []
    method = "bm25" if retriever.dense_index == "off" else "rrf"
    for case in queries:
        query = SearchQuery(intent="identify", route="semantic", filters=SearchFilters(), required_semantic=[case["q"]])
        started = perf_counter()
        result = retriever.search(query, method=method, k=len(retriever.items))
        durations.append((perf_counter() - started) * 1000)
        positions = {hit.item.key: pos for pos, hit in enumerate(result.hits, start=1)}
        rows.append({
            "case": case.get("id", case["q"]),
            "ranks": {key: positions.get(key) for key in case["target"]},
            "retrieval_ms": round(durations[-1], 2),
        })
    p95 = sorted(durations)[math.ceil(len(durations) * 0.95) - 1]
    return {
        "queries": len(durations), "method": method, "p95_retrieval_ms": round(p95, 2),
        "cases": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries", type=Path, help="ml/eval/known-item-queries.json")
    args = parser.parse_args()
    cases = json.loads(args.queries.read_text(encoding="utf-8"))["queries"]
    logging.basicConfig(level=logging.INFO)
    started = perf_counter()
    search = create_text_search(get_settings())
    startup_s = perf_counter() - started
    retriever = search.service.retriever
    metrics = measure_queries(retriever, cases)
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS returns bytes, Linux (including the dev container) returns KiB.
    rss_mib = peak_rss / (1024 ** 2 if sys.platform == "darwin" else 1024)
    print(json.dumps({
        "titles": len(retriever.items), "dense_index": retriever.dense_index,
        "chunks": len(retriever.chunks.owner) if retriever.chunks is not None else 0,
        "startup_s": round(startup_s, 3), "peak_rss_mib": round(rss_mib, 1), **metrics,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
