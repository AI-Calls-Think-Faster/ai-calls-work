"""Run a search variant without LLM caches and retain one auditable observation per query."""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))
from ivi_ml.contracts import InputContext
from ivi_ml.llm import LLMUnavailable
from src.services.ml import build_search_service


def build_variant(name):
    if name != "A":
        raise NotImplementedError(f"{name}: адаптер ранжировщика ещё не реализован")
    return build_search_service(dense=False, cache_llm=False)


async def observe(search, case):
    start = time.perf_counter()
    try:
        result = await search(InputContext(input_type="text", user_query=case["query"]), k=10)
    except LLMUnavailable:
        return {"id": case["id"], "error": "parser_unavailable", "ms": round((time.perf_counter() - start) * 1000)}
    evidence = result.debug.get("evidence") or {}
    if result.trace.parser_cached or evidence.get("cached"):
        raise ValueError("Для замера нужен холодный LLM")
    return {
        "id": case["id"], "ms": round((time.perf_counter() - start) * 1000),
        "items": [f"{i.table}:{i.id}" for i in result.items],
        "unverified": [f"{i.table}:{i.id}" for i in result.unverified_items],
        "clarification": result.clarification.question if result.clarification else None,
        "parser_question": (result.debug.get("search_query") or {}).get("clarification"),
        "adjustments": result.debug.get("parser_adjustments", []),
        "intent": result.trace.intent, "route": result.trace.route,
        "parser": result.trace.models.parser, "checker": result.trace.models.checker,
        "checker_failed": evidence.get("failed_batches", 0), "method": result.trace.retrieval_method,
    }


async def run(search, cases, destination, interval_s=0):
    with destination.open("x", encoding="utf-8") as file:
        for case in cases:
            observation = await observe(search, case)
            file.write(json.dumps(observation, ensure_ascii=False) + "\n")
            file.flush()
            if interval_s:
                await asyncio.sleep(interval_s)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("A", "B", "C"), default="A")
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("abc-cases.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=0, help="Пауза между запросами вне измерения, секунды")
    args = parser.parse_args()
    if args.interval < 0:
        parser.error("--interval must be nonnegative")
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    asyncio.run(run(build_variant(args.variant).search, cases, args.output, args.interval))


if __name__ == "__main__":
    main()
