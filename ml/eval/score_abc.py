"""Score blinded judgments and catalog predicates independently of the search implementation."""
import argparse
import json
from collections import Counter
from math import ceil
from pathlib import Path


def fraction(numerator, denominator):
    return {"n": numerator, "of": denominator, "rate": round(numerator / denominator, 4) if denominator else None}


def conforms(card, filters):
    for name, value in filters.items():
        if name in ("genres", "categories"):
            if not set(value).issubset(card[name]):
                return False
        elif name == "origin_country":
            countries = card[name] if isinstance(card[name], list) else [card[name]]
            if set(value).isdisjoint(countries):
                return False
        elif name in ("year_from", "year_to"):
            year = next(iter(card["years"] or ()), None)
            if year is None or (year < value if name == "year_from" else year > value):
                return False
        elif name in ("age_max", "duration_max_minutes", "season_count_max", "episode_count_max", "rating_min"):
            field = {"age_max": "age_restriction", "duration_max_minutes": "duration_minutes",
                     "season_count_max": "season_count", "episode_count_max": "episode_count",
                     "rating_min": "ivi_rating"}[name]
            actual = card[field]
            if actual is None or (actual < value if name == "rating_min" else actual > value):
                return False
        elif card["table" if name == "content_type" else name] != value:
            return False
    return True


def score(cases, observations, catalog):
    by_id = {c["id"]: c for c in cases}
    seen = set()
    tally = Counter()
    times = []
    for row in observations:
        case = by_id[row["id"]]
        if row["id"] in seen:
            raise ValueError(f"duplicate observation: {row['id']}")
        seen.add(row["id"])
        if "error" in row:
            tally["errors"] += 1
            continue
        times.append(row["ms"])
        items = row["items"]
        tally["degraded"] += bool(row.get("checker_failed"))
        asked = bool(row["clarification"])
        tally["asked"] += asked
        if case["kind"] == "clarify":
            tally["ambiguous"] += 1
            tally["needed_asked"] += asked
        if case["kind"] == "identify":
            tally["identify"] += 1
            tally["first"] += items[:1] == [case["target"]]
            tally["found"] += case["target"] in items[:10]
        if case["kind"] == "recommend":
            tally["slots"] += 3
            for key in items[:3]:
                label = case.get("judgments", {}).get(key, "unknown")
                tally[label] += 1
        if case.get("filters"):
            for key in items:
                tally["filtered"] += 1
                tally["conforming"] += key in catalog and conforms(catalog[key], case["filters"])
    times.sort()
    return {
        "cases": len(cases), "attempted": len(seen), "answers": len(times), "errors": tally["errors"],
        "answers_with_checker_failure": tally["degraded"],
        "top1": fraction(tally["first"], tally["identify"]),
        "recall_at_10": fraction(tally["found"], tally["identify"]),
        "precision_at_3_lower": fraction(tally["yes"], tally["slots"]),
        "precision_at_3_upper": fraction(tally["yes"] + tally["unknown"], tally["slots"]),
        "filter_compliance": fraction(tally["conforming"], tally["filtered"]),
        "clarification_rate": fraction(tally["asked"], len(times)),
        "clarification_when_needed": fraction(tally["needed_asked"], tally["ambiguous"]),
        "latency_ms": {f"p{p}": times[ceil(len(times)*p/100)-1] if times else None for p in (50, 95)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("titles", type=Path)
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("abc-cases.json"))
    args = parser.parse_args()
    with args.titles.open(encoding="utf-8") as file:
        catalog = {f"{x['table']}:{x['id']}": x for x in map(json.loads, file)}
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    rows = [json.loads(l) for l in args.observations.read_text(encoding="utf-8").splitlines()]
    print(json.dumps(score(cases, rows, catalog), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
