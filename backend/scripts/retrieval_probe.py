"""Замер смыслового отбора: BM25, плотные векторы и их слияние RRF на одних запросах.

    python scripts/retrieval_probe.py [--no-dense] [--k 5]

Каталог читается из PostgreSQL (`POSTGRES__*`), модель векторов — `EMBEDDING_MODEL`.

1. Запросы разбираются парсером один раз и замораживаются в ml/eval/retrieval-queries.json:
   метрика не плавает вместе с ответами LLM. Пересобрать — `--reparse`.
2. Топ-k каждого метода сливается в общий пул без пометки метода, перемешанный по
   хэшу ключа: var/retrieval-pool.json. Его размечают вслепую в ml/eval/retrieval-labels.json
   как {"запрос": {"movie:123": 1 | 0}}.
3. Если разметка есть, печатается P@k по каждому методу и запросу; неразмеченные
   позиции показываются отдельно, а не считаются нерелевантными.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.config import get_settings  # noqa: E402
from src.db import connect  # noqa: E402
from ivi_ml.catalog import load_catalog  # noqa: E402
from ivi_ml.retrieval import Embedder, Retriever  # noqa: E402
from ivi_ml.vocab import load_vocab  # noqa: E402
from src.web.repositories.catalog import PostgresCatalogRepository  # noqa: E402
from src.web.schemas.search import SearchQuery  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
EVAL = BACKEND.parent / "ml" / "eval"  # контрольные запросы и разметка — у ML-пакета
QUERIES_PATH = EVAL / "retrieval-queries.json"
LABELS_PATH = EVAL / "retrieval-labels.json"

# Зафиксированы до первого прогона (05.12.2026): смысловые запросы контрольной выборки
# из docs/ivi/03-review.md, запросы прошлого замера парсера и новые перефразировки.
QUERIES = [
    "Фильмы про бои на истребителях",
    "Лёгкая комедия про айтишников для вечера с друзьями",
    "Комедия 1990-х, действие во Франции",
    "Фильм с Хабенским про врачей",
    "Мультфильм для ребёнка 5 лет, только не страшный",
    "Корейский сериал про любовь, не старше 2015 года",
    "Фильм, где герой прыгает с поезда в пустыне",
    "Сериал про подростков в школе",
    "Фильм про ограбление банка",
    "Что-нибудь про космос и выживание в одиночку",
    "Документальный фильм про животных",
    "Детектив про расследование убийства в маленьком городе",
]


async def parse_all(pause: float) -> dict[str, dict]:
    from src.services.ml import get_query_parser
    from src.web.schemas.context import InputContext

    parser = get_query_parser()
    out = {}
    for i, text in enumerate(QUERIES):
        if i and pause:
            await asyncio.sleep(pause)
        r = await parser.parse(InputContext(input_type="text", user_query=text))
        out[text] = {"model": r.model, "query": r.query.model_dump(mode="json")}
        print(f"разобран: {text} ({r.model}{', кэш' if r.cached else ''})")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--no-dense", action="store_true")
    ap.add_argument("--reparse", action="store_true")
    ap.add_argument("--pause", type=float, default=0)
    args = ap.parse_args()

    if args.reparse or not QUERIES_PATH.exists():
        parsed = asyncio.run(parse_all(args.pause))
        QUERIES_PATH.parent.mkdir(parents=True, exist_ok=True)
        QUERIES_PATH.write_text(json.dumps(parsed, ensure_ascii=False, indent=1), encoding="utf-8")
    parsed = json.loads(QUERIES_PATH.read_text(encoding="utf-8"))

    settings = get_settings()
    with connect() as conn:
        items = load_catalog(PostgresCatalogRepository(conn).fetch_all(), load_vocab())
    embedder = None if args.no_dense else Embedder(settings.embedding_model)
    retriever = Retriever(items, embedder=embedder, index_dir=settings.index_dir)
    methods = ["bm25"] if embedder is None else ["bm25", "dense", "rrf"]

    labels = json.loads(LABELS_PATH.read_text(encoding="utf-8")) if LABELS_PATH.exists() else {}
    pool_out, table = {}, {m: [] for m in methods}
    for text, entry in parsed.items():
        q = SearchQuery.model_validate(entry["query"])
        tops, trace = {}, {}
        for m in methods:
            r = retriever.search(q, k=args.k, method=m)
            tops[m] = [h.item for h in r.hits]
            trace[m] = r.trace
        pool = {it.key: it for top in tops.values() for it in top}
        keys = sorted(pool, key=lambda k: hashlib.sha256(f"{text}|{k}".encode()).hexdigest())
        pool_out[text] = {
            "route": q.route, "filters": q.filters.model_dump(exclude_defaults=True),
            "semantic_text": trace[methods[0]].get("semantic_text", ""),
            "candidates": [{"key": k, "title": pool[k].title, "genres": pool[k].genres,
                            "year": pool[k].year, "synopsis": pool[k].synopsis} for k in keys],
        }
        print(f"\n■ {text}  route={q.route} пул={trace[methods[0]]['candidates_after_filter']} "
              f"timings={trace[methods[-1]].get('timings_ms')}")
        q_labels = labels.get(text, {})
        for m in methods:
            marks = [q_labels.get(it.key) for it in tops[m]]
            known = [x for x in marks if x is not None]
            # короткий топ не дотягивает до k: недостающие места — промах, а не пропуск запроса
            p = sum(known) / args.k if len(known) == len(marks) else None
            if p is not None:
                table[m].append(p)
            shown = ", ".join(f"{it.title} ({'?' if x is None else x})" for it, x in zip(tops[m], marks))
            print(f"  {m:5} P@{args.k}={'—' if p is None else f'{p:.1f}'}: {shown}")

    out = BACKEND / "var" / "retrieval-pool.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pool_out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nпул для разметки: {out}")
    for m in methods:
        if table[m]:
            print(f"{m:5} средний P@{args.k} = {statistics.mean(table[m]):.2f} по {len(table[m])} запросам")


if __name__ == "__main__":
    main()
