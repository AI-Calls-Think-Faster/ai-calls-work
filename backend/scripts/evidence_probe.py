"""Замер проверки условий (Evidence Checker) на размеченных парах «запрос × тайтл».

    python scripts/evidence_probe.py [--models itmai:deepseek-v4.1-flash] [--no-cache] [--pause 12]
        [--data ../docs/ivi/research/2026-12-05-evidence.json] [--out var/evidence-probe.json]

Пары — `blind_labels` из файла исследования 05.12: запросы S01–S28 и синтетические N03/N04
(в каталоге ответа нет). Условие — поле `need` запроса, кандидаты — размеченные тайтлы,
одна пачка на запрос. Метка yes/no/unknown сравнивается с решением проверки:
confirmed / rejected / unverified.

Критерий (записан в бюро до замера): точность confirmed ≥ 0,6, ложные отказы (метка yes →
rejected) ≤ 20 %, на N03/N04 ни одного confirmed. Разметку делал ИИ: это сверка LLM с LLM.
Нужен PostgreSQL с каталогом и ключ провайдера из цепочки в backend/.env.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ivi_ml.catalog import load_catalog  # noqa: E402
from ivi_ml.evidence import CheckCondition, EvidenceChecker, decide  # noqa: E402
from ivi_ml.vocab import load_vocab  # noqa: E402
from src.core.config import get_settings  # noqa: E402
from src.db import connect  # noqa: E402
from src.services.ml import build_llm  # noqa: E402
from src.web.repositories.catalog import PostgresCatalogRepository  # noqa: E402

DEFAULT_DATA = Path(__file__).resolve().parents[2] / "docs" / "ivi" / "research" / "2026-12-05-evidence.json"
DECISION_OF = {"confirmed": "yes", "rejected": "no", "unverified": "unknown"}


def ratio(a: int, b: int) -> float | None:
    return round(a / b, 3) if b else None


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="itmai:deepseek-v4.1-flash")
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--out", type=Path, default=Path("var/evidence-probe.json"))
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--only", help="id запросов через запятую")
    ap.add_argument("--pause", type=float, default=0, help="пауза между запросами, с (TPM free-тира Groq)")
    args = ap.parse_args()

    s = get_settings()
    models = tuple(m.strip() for m in args.models.split(",") if m.strip())
    llm = build_llm(s, models=models, cache_dir=None if args.no_cache else s.llm_cache_dir)
    checker = EvidenceChecker(llm)

    data = json.loads(args.data.read_text(encoding="utf-8"))
    queries = {q["id"]: q for q in data["queries"]}
    with connect() as conn:
        catalog = {it.key: it for it in load_catalog(PostgresCatalogRepository(conn).fetch_all(), load_vocab())}

    only = set(args.only.split(",")) if args.only else None
    rows, confusion, missing_keys = [], Counter(), []
    for qid, labels in data["blind_labels"].items():
        if only and qid not in only:
            continue
        q = queries[qid]
        if rows and args.pause:
            await asyncio.sleep(args.pause)
        cond = CheckCondition("s-1", "require", q["need"])
        items = [catalog[k] for k in labels if k in catalog]
        missing_keys += [k for k in labels if k not in catalog]
        started = time.perf_counter()
        report = await checker.check([cond], items)
        wall_ms = round((time.perf_counter() - started) * 1000)
        pairs = []
        for it in items:
            if not report.checked(it.key):
                verdict, quote = "failed", None
            else:
                check = report.verdicts[it.key]["s-1"]
                verdict, quote = DECISION_OF[decide(report.verdicts[it.key], [cond])], check.quote
            label = labels[it.key]
            confusion[(label, verdict)] += 1
            pairs.append({"key": it.key, "title": it.title, "label": label, "verdict": verdict, "quote": quote})
        rows.append({
            "id": qid, "need": q["need"], "expected": q.get("expected"), "models": report.models,
            "cached": report.cached, "failed": report.failed_batches, "downgraded": report.downgraded,
            "usage": report.usage, "ms": wall_ms, "errors": report.errors, "pairs": pairs,
        })
        got = Counter(p["verdict"] for p in pairs)
        print(f"{qid}: {dict(got)} · {wall_ms} мс · {','.join(report.models) or 'нет ответа'}"
              f"{' · понижено ' + str(report.downgraded) if report.downgraded else ''}", flush=True)

    def c(label: str, verdict: str) -> int:
        return confusion[(label, verdict)]

    labelled_yes = sum(v for (lab, _), v in confusion.items() if lab == "yes")
    confirmed_known = c("yes", "yes") + c("no", "yes")
    synthetic = [p for r in rows if r["expected"] == "no_evidence" for p in r["pairs"]]
    live = [r for r in rows if not r["cached"]]
    summary = {
        "models": args.models,
        "pairs": sum(confusion.values()),
        "confusion": {f"{lab}->{ver}": n for (lab, ver), n in sorted(confusion.items())},
        "precision_confirmed": ratio(c("yes", "yes"), confirmed_known),
        "recall_yes": ratio(c("yes", "yes"), labelled_yes),
        "false_rejection": ratio(c("yes", "no"), labelled_yes),
        "no_rejected": ratio(c("no", "no"), sum(v for (lab, _), v in confusion.items() if lab == "no")),
        "synthetic_confirmed": sum(p["verdict"] == "yes" for p in synthetic),
        "base_rate_yes": ratio(labelled_yes, labelled_yes + sum(
            v for (lab, _), v in confusion.items() if lab == "no")),
        "failed_batches": sum(r["failed"] for r in rows),
        "downgraded": sum(r["downgraded"] for r in rows),
        "batch_ms_median": statistics.median([r["ms"] for r in live]) if live else None,
        "batch_ms_max": max((r["ms"] for r in live), default=None),
        "completion_tokens_median": statistics.median(
            [r["usage"].get("completion_tokens", 0) for r in live]) if live else None,
        "prompt_tokens_median": statistics.median(
            [r["usage"].get("prompt_tokens", 0) for r in live]) if live else None,
        "missing_keys": missing_keys,
    }
    summary["criterion"] = {
        "precision>=0.6": (summary["precision_confirmed"] or 0) >= 0.6,
        "false_rejection<=0.2": (summary["false_rejection"] or 0) <= 0.2,
        "synthetic_confirmed==0": summary["synthetic_confirmed"] == 0,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
