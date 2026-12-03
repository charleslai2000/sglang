#!/usr/bin/env python3
"""Run exact lm-eval completion payloads under controlled stop-list conditions."""

import argparse
import concurrent.futures
import json
import pathlib
import time

import requests

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--cases", required=True)
p.add_argument("--out", required=True)
p.add_argument("--workers", type=int, default=16)
p.add_argument("--max-tokens", type=int, default=1024)
p.add_argument("--seed", type=int, default=0)
p.add_argument(
    "--stop-mode", choices=("question_only", "question_and_eos"), required=True
)
a = p.parse_args()
cases = json.loads(pathlib.Path(a.cases).read_text())["cases"]
stops = ["Question:"] if a.stop_mode == "question_only" else ["Question:", "<eos>"]


def request(item):
    idx, case = item
    body = {
        "prompt": case["prompt_ids_off"],
        "model": "gemma4",
        "max_tokens": a.max_tokens,
        "temperature": 0,
        "stop": stops,
        "seed": a.seed,
    }
    started = time.time()
    response = requests.post(
        f"http://127.0.0.1:{a.port}/v1/completions", json=body, timeout=3600
    )
    response.raise_for_status()
    payload = response.json()
    choice = payload["choices"][0]
    return {
        "index": idx,
        "key": case["key"],
        "target": case["target"],
        "prompt_ids": case["prompt_ids_off"],
        "request_body": body,
        "text": choice.get("text", ""),
        "finish_reason": choice.get("finish_reason"),
        "usage": payload.get("usage"),
        "elapsed_s": round(time.time() - started, 3),
        "raw_response": payload,
    }


with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
    rows = list(pool.map(request, enumerate(cases)))
rows.sort(key=lambda x: x["index"])
result = {
    "endpoint": "/v1/completions via lm_eval proxy",
    "protocol": "HF token IDs; singleton batch unwrapped; temperature=0; fixed official prompt order",
    "stop_mode": a.stop_mode,
    "stops": stops,
    "workers": a.workers,
    "max_tokens": a.max_tokens,
    "seed": a.seed,
    "n": len(rows),
    "rows": rows,
}
pathlib.Path(a.out).write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))
