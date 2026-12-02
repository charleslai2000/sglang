#!/usr/bin/env python3
"""Capture teacher-forced greedy trajectories from llama.cpp using fixed token IDs."""

import argparse, json, time
from pathlib import Path
import requests

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--out", required=True)
p.add_argument(
    "--inputs", default="/data/sglang-hicache/gemma4-12b/runs/t0211/fixed-inputs.json"
)
a = p.parse_args()
data = json.load(open(a.inputs))
s = requests.Session()
url = f"http://127.0.0.1:{a.port}/completion"
result = {"input_file": a.inputs, "cases": []}
for x in data["items"]:
    ids = x["token_ids"]
    start = time.time()
    r = s.post(
        url,
        json={
            "prompt": ids,
            "n_predict": min(32, 8192 - len(ids) - 1),
            "temperature": 0,
            "top_k": 1,
            "n_probs": 20,
            "return_tokens": True,
            "cache_prompt": False,
            "id_slot": 0,
        },
        timeout=1800,
    )
    r.raise_for_status()
    d = r.json()
    result["cases"].append(
        {
            "subject": x["subject"],
            "doc_id": x["doc_id"],
            "question_id": x["question_id"],
            "input_token_count": len(ids),
            "elapsed_s": round(time.time() - start, 3),
            "response": d,
        }
    )
    print(
        x["subject"],
        x["doc_id"],
        "prompt",
        len(ids),
        "elapsed",
        result["cases"][-1]["elapsed_s"],
        flush=True,
    )
Path(a.out).write_text(json.dumps(result))
