"""Re-run the frozen Ivi queries with BM25 and carry forward only existing labels."""

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path

from ivi_ml.catalog import load_catalog
from ivi_ml.contracts import SearchQuery
from ivi_ml.retrieval import Retriever
from ivi_ml.vocab import load_vocab
from scripts.export_ivi import write_rows
from src.db.ivi_dump import read_dump


def describe_results(rankings, labels):
    results = [labels.get(key, "unknown") for key in rankings]
    return {
        "items": rankings,
        "confirmed": results.count("yes"),
        "unresolved": results.count("unknown"),
    }


def score_frozen_cases(rankings):
    positions = 3 * len(rankings)
    if not positions:
        raise ValueError("The frozen benchmark has no semantic queries")
    confirmed = sum(row["confirmed"] for row in rankings)
    unresolved = sum(row["unresolved"] for row in rankings)
    return {
        "queries": len(rankings),
        "confirmed_hits": sum(row["confirmed"] > 0 for row in rankings),
        "confirmed_positions": confirmed,
        "unresolved_positions": unresolved,
        "precision_at_3_lower": round(confirmed / positions, 4),
        "precision_at_3_upper": round((confirmed + unresolved) / positions, 4),
    }


def compare(catalog, documents, evidence):
    with catalog.open("rb") as file:
        catalog_hash = hashlib.file_digest(file, "sha256").hexdigest()
    if catalog_hash != evidence["db_sha256"]:
        raise ValueError("The catalog differs from the frozen benchmark dump")
    rows = sorted(read_dump(catalog), key=lambda row: (row.content_type == "compilation", row.id))
    items = load_catalog(rows, load_vocab())
    with documents.open(encoding="utf-8") as file:
        descriptions = {}
        for line in file:
            row = json.loads(line)
            if row["description"]:
                descriptions[f"{row['table']}:{row['id']}"] = row["description"]
    enriched = [replace(item, synopsis=descriptions.get(item.key, item.synopsis)) for item in items]
    retrievers = {"dump": Retriever(items), "ivi_description": Retriever(enriched)}

    frozen = evidence["queries"]
    extension = evidence.get("enrichment_extension", {})
    labels = evidence["blind_labels"] | extension.get("confirmed_targets", {})
    results = {}
    for case in [*frozen, *extension.get("queries", [])]:
        query = SearchQuery(
            route=case["route"],
            filters=case.get("filters", {}),
            required_semantic=[case["need"]] if "need" in case else [],
        )
        results[case["id"]] = {
            variant: describe_results(
                [hit.item.key for hit in retriever.search(query, k=3, method="bm25").hits],
                labels.get(case["id"], {}),
            )
            for variant, retriever in retrievers.items()
        }
    evaluated = [case["id"] for case in frozen if case["id"].startswith("S")]
    return {
        "catalog_sha256": catalog_hash,
        "catalog_total": len(items),
        "description_count": len(descriptions),
        "frozen_queries": len(frozen),
        "summary": {
            variant: score_frozen_cases([results[query_id][variant] for query_id in evaluated])
            for variant in retrievers
        },
        "queries": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("documents", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    write_rows(args.output, [compare(args.catalog.resolve(), args.documents, evidence)])
    print(args.output)


if __name__ == "__main__":
    main()
