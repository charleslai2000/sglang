#!/usr/bin/env python3
"""Bounded concurrent native C OFF/1024 replay matching T021 API concurrency."""

import argparse, concurrent.futures, json, pathlib, time
import requests

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--cases", required=True)
p.add_argument("--out", required=True)
p.add_argument("--workers", type=int, default=16)
a = p.parse_args()
cases = json.load(open(a.cases))["cases"]


def run(case):
    body = {
        "input_ids": case["prompt_ids_off"],
        "sampling_params": {
            "temperature": 0,
            "top_p": 1,
            "max_new_tokens": 1024,
            "stop": ["Question:"],
            "stop_token_ids": [1, 50, 106],
        },
        "return_token_ids": True,
        "return_logprob": False,
    }
    t = time.time()
    r = requests.post(f"http://127.0.0.1:{a.port}/generate", json=body, timeout=5400)
    r.raise_for_status()
    d = r.json()
    m = d.get("meta_info", {})
    row = {
        "key": case["key"],
        "target": case["target"],
        "strict_pair": case["strict_pair"],
        "prompt_ids": case["prompt_ids_off"],
        "prompt_tokens": len(case["prompt_ids_off"]),
        "output_ids": d.get("output_ids", m.get("output_ids")) or [],
        "text": d.get("text", ""),
        "finish": {
            "finish_reason": m.get("finish_reason"),
            "stop_reason": m.get("stop_reason"),
            "completion_tokens": m.get("completion_tokens"),
            "prompt_tokens": m.get("prompt_tokens"),
        },
        "elapsed_s": round(time.time() - t, 3),
        "raw": d,
    }
    row["generated_token_count"] = len(row["output_ids"])
    return row


with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
    rows = list(pool.map(run, cases))
for row in rows:
    print(row["key"], row["generated_token_count"], row["finish"], flush=True)
pathlib.Path(a.out).write_text(
    json.dumps(
        {
            "workers": a.workers,
            "mode": "off",
            "budget": 1024,
            "stop_strings": ["Question:"],
            "stop_token_ids": [1, 50, 106],
            "rows": rows,
        },
        indent=2,
    )
    + "\n"
)
print("wrote", a.out, "rows", len(rows))
