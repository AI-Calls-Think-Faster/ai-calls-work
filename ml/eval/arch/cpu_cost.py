"""Цена bge-m3 на CPU: задержка кодирования запроса и скорость кодирования чанков.

    python eval/arch/cpu_cost.py <папка из prep.py> <число потоков>
"""
import json, sys, time, statistics
from pathlib import Path
import torch
from transformers import AutoModel, AutoTokenizer
d = Path(sys.argv[1]); torch.set_num_threads(int(sys.argv[2]))
tok = AutoTokenizer.from_pretrained("BAAI/bge-m3"); m = AutoModel.from_pretrained("BAAI/bge-m3").eval()
qs = [json.loads(l)["text"] for l in (d / "queries.jsonl").open(encoding="utf-8")]
ch = [json.loads(l)["text"] for l in (d / "chunks.jsonl").open(encoding="utf-8")][::110][:320]
def enc(t, ml):
    with torch.inference_mode():
        b = tok(t, padding=True, truncation=True, max_length=ml, return_tensors="pt"); m(**b)
enc(qs[:2], 256)
ts = []
for q in qs:
    t0 = time.perf_counter(); enc([q], 256); ts.append((time.perf_counter() - t0) * 1000)
print("threads", sys.argv[2], "query ms p50", round(statistics.median(ts)), "p95", round(sorted(ts)[int(.95 * len(ts)) - 1]))
t0 = time.perf_counter()
for s in range(0, len(ch), 32): enc(ch[s:s + 32], 512)
dt = time.perf_counter() - t0
print("chunks/s", round(len(ch) / dt, 1), "-> 35338 chunks", round(35338 / (len(ch) / dt) / 60), "min")
