"""bge-m3 как в ivi_ml.retrieval.Embedder (CLS + L2), fp16 на GPU. Аргументы: папка с *.jsonl, max_length."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

d, max_len = Path(sys.argv[1]), int(sys.argv[2])
tok = AutoTokenizer.from_pretrained("BAAI/bge-m3")
model = AutoModel.from_pretrained("BAAI/bge-m3", torch_dtype=torch.float16).to("cuda").eval()
for name in (sys.argv[3:] or ("queries", "docs", "chunks")):
    texts = [json.loads(line)["text"] for line in (d / f"{name}.jsonl").open(encoding="utf-8")]
    order = np.argsort([len(t) for t in texts])  # близкие длины в пачке — меньше паддинга
    vecs = np.zeros((len(texts), 1024), dtype=np.float16)
    t0 = time.time()
    with torch.inference_mode():
        for s in range(0, len(texts), 32):
            idx = order[s:s + 32]
            b = tok([texts[i] for i in idx], padding=True, truncation=True, max_length=max_len,
                    return_tensors="pt").to("cuda")
            cls = model(**b).last_hidden_state[:, 0]
            vecs[idx] = torch.nn.functional.normalize(cls.float(), dim=-1).cpu().numpy().astype(np.float16)
            if s % 3200 == 0:
                print(name, s, len(texts), round(time.time() - t0), flush=True)
    np.save(d / f"{name}.npy", vecs)
    print(name, "done", len(texts), round(time.time() - t0), "s", flush=True)
print("DONE", flush=True)
