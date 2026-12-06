"""Measure the confirmed top five through a running FastAPI instance."""
import argparse
import json
import math
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx

TIMINGS = ("parse_ms", "retrieval_ms", "check_ms", "total_ms")


def measure_case(client: httpx.Client, case: dict) -> dict:
    row = {"case": case["id"]}
    started = perf_counter()
    try:
        response = client.post("/api/v1/search/text", json={"query": case["q"], "limit": 5})
    except httpx.RequestError as error:
        return {**row, "error": type(error).__name__}
    row.update(status=response.status_code, request_id=response.headers.get("X-Request-ID"),
               http_ms=round((perf_counter() - started) * 1000))
    if response.status_code != 200:
        return row
    body = response.json()
    trace = body["trace"]
    hits = {f"{item['table']}:{item['id']}" for item in body["items"][:5]}
    row.update(confirmed_targets=sorted(hits.intersection(case["target"])),
               timings_ms=trace["timings_ms"], models=trace["models"], parser_cached=trace["parser_cached"])
    return row


def summarize(rows: list[dict]) -> dict:
    stats = {}
    for field in TIMINGS:
        samples = sorted(row["timings_ms"][field] for row in rows
                         if row.get("timings_ms", {}).get(field) is not None)
        if samples:
            stats[field] = {"n": len(samples), "p50": median(samples),
                            "p95": samples[math.ceil(0.95 * len(samples)) - 1]}
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))["queries"]
    with httpx.Client(base_url=args.url, timeout=180) as client:
        ready = client.get("/api/v1/ready")
        ready.raise_for_status()
        if ready.json()["mode"] != "f2":
            raise SystemExit("Для этого замера нужен F2")
        rows = [measure_case(client, case) for case in cases]
    print(json.dumps({"cases": rows, "timings_ms": summarize(rows)}, ensure_ascii=False, indent=2))
    for row in rows:
        models = row.get("models", {})
        checker_models = (models.get("checker") or "").split(", ")
        if (row.get("status") != 200 or row.get("parser_cached") or
                not models.get("parser", "").startswith("itmai:") or
                any(name and not name.startswith("itmai:") for name in checker_models)):
            raise SystemExit(1)
    if not rows:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
