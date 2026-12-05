"""Посчитать метрики слепой разметки по замороженному пулу исследования."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

TOP_K = 3
LABELS = {"yes", "no", "unknown"}


def read_review(path: Path, keys: dict[str, str | None], reviewer: str | None = None) -> dict[str, str]:
    labels = {}
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as file:
        header = file.readline()
        dialect = csv.Sniffer().sniff(header, delimiters=",;\t")
        file.seek(0)
        rows = csv.DictReader(file, dialect=dialect)
        if not {"id", "label"} <= set(rows.fieldnames or []):
            raise ValueError(f"{path.name}: нужны колонки id и label")
        if reviewer is not None and "reviewer" not in rows.fieldnames:
            raise ValueError(f"{path.name}: для фильтра оценщика нужна колонка reviewer")
        for row in rows:
            blind_id = (row["id"] or "").strip()
            if blind_id not in keys or blind_id in seen:
                raise ValueError(f"{path.name}: неизвестный или повторный id {blind_id!r}")
            seen.add(blind_id)
            if reviewer is not None and row["reviewer"] != reviewer:
                continue
            label = (row["label"] or "").strip().lower()
            if not label:
                continue
            if label not in LABELS or keys[blind_id] is None:
                raise ValueError(f"{path.name}: некорректная метка {label!r} у {blind_id}")
            labels[blind_id] = label
    return labels


def score_rankings(queries: list[dict], keys: dict[str, str | None], labels: dict[str, str]) -> dict:
    reverse = {(blind_id.rsplit("-", 1)[0], key): blind_id for blind_id, key in keys.items() if key is not None}
    results: dict[str, Counter] = {}
    for query in queries:
        for method, ranked_keys in query["ranking"].items():
            tally = results.setdefault(method, Counter())
            if not ranked_keys:
                tally["empty_queries"] += 1
                continue
            tally["nonempty_queries"] += 1
            ranks = [labels.get(reverse[query["qid"], key]) for key in ranked_keys[:TOP_K]]
            if None in ranks:
                continue
            tally["fully_labeled_queries"] += 1
            tally["confirmed"] += ranks.count("yes")
            tally["unknown"] += ranks.count("unknown")
    output = {}
    for method, tally in results.items():
        denominator = TOP_K * tally["fully_labeled_queries"]
        output[method] = {
            "nonempty_queries": tally["nonempty_queries"],
            "empty_queries": tally["empty_queries"],
            "fully_labeled_queries": tally["fully_labeled_queries"],
            "confirmed": tally["confirmed"],
            "unknown": tally["unknown"],
            "precision_at_3": round(tally["confirmed"] / denominator, 4) if denominator else None,
        }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="JSON с blind_key и offline.fresh")
    parser.add_argument("reviews", type=Path, nargs="+", help="Независимо заполненные CSV, по одному на человека")
    parser.add_argument("--reviewer", choices=("human", "assistant"), help="Фильтр по происхождению меток в общем CSV")
    parser.add_argument("--out", type=Path, help="Записать результаты в JSON")
    args = parser.parse_args()
    if len(args.reviews) > 2:
        parser.error("Поддерживаются один или два независимых CSV")
    try:
        data = json.loads(args.evidence.read_text(encoding="utf-8"))
        keys = {row["id"]: row["key"] for row in data["blind_key"]}
        queries = data["offline"]["fresh"]
        labels = [read_review(path, keys, args.reviewer) for path in args.reviews]
        result = {"queries": len(queries), "candidate_rows": sum(key is not None for key in keys.values()),
                  "reviewers": [{"labels": dict(Counter(review.values())),
                                 "scores": score_rankings(queries, keys, review)} for review in labels]}
        if len(labels) == 2:
            first, second = labels
            overlap = first.keys() & second.keys()
            agreed = {key: first[key] for key in sorted(overlap) if first[key] == second[key]}
            result["agreement"] = {"overlap": len(overlap), "agreed": len(agreed),
                                   "rate": round(len(agreed) / len(overlap), 4) if overlap else None,
                                   "disagreement_ids": sorted(overlap - agreed.keys()),
                                   "agreed_only_scores": score_rankings(queries, keys, agreed)}
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.error(str(exc))
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()
