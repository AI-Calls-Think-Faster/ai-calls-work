"""Замер парсера на живой модели: токены, задержка, модель, разбор каждого запроса.

    python scripts/parser_probe.py [--no-cache] [--pause 16] [--out var/parser-probe.json]
        [--models itmai:deepseek-v4.1-flash,itmai:qwen3.8-27b] [--thinking on|off]

Запросы — контрольная выборка из docs/ivi/03-review.md плюс случаи на identify,
актёра, возраст и тип контента. Нужен ключ провайдера из цепочки в backend/.env:
GROQ_API_KEY для моделей без префикса, ITMAI_API_KEY для `itmai:`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.config import get_settings  # noqa: E402
from src.services.ml import build_llm  # noqa: E402
from ivi_ml.llm import LLMUnavailable  # noqa: E402
from ivi_ml.query_parser import QueryParser  # noqa: E402
from src.web.schemas.context import InputContext  # noqa: E402

QUERIES = [
    "Французские комедии",
    "Фильмы про бои на истребителях",
    "Лёгкая комедия про айтишников для вечера с друзьями",
    "Комедия 1990-х, действие во Франции",
    "Французская комедия до 1900 года",
    "Фильм с Хабенским про врачей",
    "Мультфильм для ребёнка 5 лет, только не страшный",
    "Корейский сериал про любовь, не старше 2015 года",
    "Фильм, где герой прыгает с поезда в пустыне",
    "посоветуй что-нибудь",
]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--out", type=Path, default=Path("var/parser-probe.json"))
    ap.add_argument("--pause", type=float, default=0, help="пауза между запросами, с (TPM free-тира 8K)")
    ap.add_argument("--models", help="цепочка моделей через запятую вместо LLM_PARSER_MODELS")
    ap.add_argument("--thinking", choices=("on", "off"), help="размышления моделей itmai: вместо ITMAI_THINKING")
    args = ap.parse_args()

    s = get_settings()
    if args.thinking:
        s = s.model_copy(update={"itmai_thinking": args.thinking == "on"})
    models = tuple(m.strip() for m in args.models.split(",") if m.strip()) if args.models else None
    llm = build_llm(s, models=models, cache_dir=None if args.no_cache else s.llm_cache_dir)
    parser = QueryParser(llm)

    rows = []
    for i, text in enumerate(QUERIES):
        if i and args.pause:
            await asyncio.sleep(args.pause)
        try:
            r = await parser.parse(InputContext(input_type="text", user_query=text))
        except LLMUnavailable as exc:
            print(f"✗ {text}\n  {exc}\n")
            rows.append({"query": text, "error": str(exc)})
            continue
        u = r.usage
        print(f"■ {text}\n  model={r.model} cached={r.cached} latency={r.latency_ms} мс "
              f"tokens in/out/total={u.get('prompt_tokens')}/{u.get('completion_tokens')}/{u.get('total_tokens')}")
        print("  " + r.query.model_dump_json(exclude_defaults=True))
        if r.adjustments:
            print("  поправки кода: " + "; ".join(r.adjustments))
        print()
        rows.append({
            "query": text, "model": r.model, "cached": r.cached, "latency_ms": r.latency_ms,
            "usage": u, "adjustments": r.adjustments, "parsed": r.query.model_dump(mode="json"),
        })

    live = [r for r in rows if "usage" in r and not r["cached"]]
    if live:
        totals = [r["usage"].get("total_tokens", 0) for r in live]
        prompts = [r["usage"].get("prompt_tokens", 0) for r in live]
        lat = [r["latency_ms"] for r in live]
        print(f"Живых вызовов {len(live)}: токенов на запрос медиана {statistics.median(totals):.0f} "
              f"(вход {statistics.median(prompts):.0f}), максимум {max(totals)}; "
              f"задержка медиана {statistics.median(lat):.0f} мс, максимум {max(lat)} мс")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
