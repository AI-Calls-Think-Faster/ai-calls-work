"""Тексты чанков для комплекта векторов F2 — ровно `ivi_ml.retrieval.catalog_chunks`, с ключом
строки для бэкенда. Запуск из ml/ (окружение без torch):

    python eval/arch/chunk_bundle.py <дамп>/titles.jsonl <папка>/merged/out <out>
    python eval/arch/encode.py <out> 512 chunks      # нужен GPU → <out>/chunks.npy

Строка `chunks.jsonl` ↔ строка `chunks.npy` (fp16, 1024). Ключ в базе — `content_fragments`
(`kind='chunk'`, `part_key` = первые 16 знаков `text_hash`) и `content_embeddings` с тем же
ключом, как у векторов карточек (`kind='catalog'`). `text_hash` — sha256 текста, как в
`backend/src/services/embeddings.py`: сервис при старте сверяет по нему и докодирует только новое.
"""
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # eval/
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # ml/
from enrichment_probe import load_items  # noqa: E402
from ivi_ml.enrichment import detect_lang, load_enrichment_dir  # noqa: E402
from ivi_ml.retrieval import catalog_chunks  # noqa: E402

titles, enrich, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
items = load_enrichment_dir(load_items(titles), enrich)
texts, owner = catalog_chunks(items)
out.mkdir(parents=True, exist_ok=True)
seen: set[tuple] = set()
with (out / "chunks.jsonl").open("w", encoding="utf-8") as f:
    for text, pos in zip(texts, owner.tolist()):
        it = items[pos]
        digest = sha256(text.encode()).hexdigest()
        row = {"table": it.table, "id": it.id, "part_key": digest[:16], "text_hash": digest, "text": text,
               "key": it.key, "kind": "chunk", "lang": detect_lang(text)}  # key/kind/lang — для compare.py
        assert (it.table, it.id, row["part_key"]) not in seen, "повтор ключа чанка"
        seen.add((it.table, it.id, row["part_key"]))
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
per_title = Counter(owner.tolist())
print(json.dumps({"chunks": len(texts), "titles": len(per_title), "max_per_title": max(per_title.values())}))
