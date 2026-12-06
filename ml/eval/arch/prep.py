"""Тексты для векторов: документы тайтлов, чанки внешних текстов, запросы. Запуск: python eval/arch/prep.py <titles.jsonl> <merged/out> <папка вывода>."""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # eval/
sys.path.insert(0, str(HERE.parents[1]))  # ml/
from enrichment_probe import EVAL, load_items  # noqa: E402
from ivi_ml.contracts import SearchQuery  # noqa: E402
from ivi_ml.enrichment import load_enrichment_dir  # noqa: E402
from ivi_ml.retrieval import semantic_text  # noqa: E402

SENT = re.compile(r"(?<=[.!?…])\s+")
KINDS = ("plot", "description", "season", "episode", "trivia")


def pack(text: str, limit: int = 700) -> list[str]:
    out, cur = [], ""
    for s in SENT.split(text):
        if cur and len(cur) + len(s) > limit:
            out.append(cur)
            cur = ""
        cur = f"{cur} {s}".strip()
    return out + ([cur] if cur else [])


titles, enrich, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
items = load_enrichment_dir(load_items(titles), enrich)
with (out / "docs.jsonl").open("w", encoding="utf-8") as f:
    for it in items:
        f.write(json.dumps({"key": it.key, "text": it.doc_text()}, ensure_ascii=False) + "\n")
n = 0
with (out / "chunks.jsonl").open("w", encoding="utf-8") as f:
    for it in items:
        srcs = [("ivi", "ru", f"{it.title}. {it.evidence_text}")]
        srcs += [(fr.kind, fr.lang, fr.body) for fr in it.fragments if fr.kind in KINDS]
        for kind, lang, body in srcs:
            for p in pack(body):
                f.write(json.dumps({"key": it.key, "kind": kind, "lang": lang, "text": p}, ensure_ascii=False) + "\n")
                n += 1
with (out / "frags.jsonl").open("w", encoding="utf-8") as f:
    for it in items:
        srcs = [("ivi", "ru", f"{it.title}. {it.evidence_text}")]
        srcs += [(fr.kind, fr.lang, fr.body) for fr in it.fragments if fr.kind in KINDS]
        for kind, lang, body in srcs:
            f.write(json.dumps({"key": it.key, "kind": kind, "lang": lang, "text": body}, ensure_ascii=False) + "\n")
qs = [e["q"] for e in json.loads((EVAL / "known-item-queries.json").read_text(encoding="utf-8"))["queries"]]
parsed = json.loads((EVAL / "retrieval-queries.json").read_text(encoding="utf-8"))
qs += [semantic_text(SearchQuery.model_validate(e["query"])) for e in parsed.values()]
with (out / "queries.jsonl").open("w", encoding="utf-8") as f:
    for q in qs:
        f.write(json.dumps({"text": q}, ensure_ascii=False) + "\n")
print(len(items), n, len(qs))
