#!/usr/bin/env python3
"""Replay C requests through lm_eval's completions/proxy request shape."""

import argparse, concurrent.futures, json, pathlib, time
import requests

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--cases", required=True)
p.add_argument("--out", required=True)
p.add_argument("--workers", type=int, default=16)
p.add_argument("--max-tokens", type=int, default=1024)
p.add_argument("--seed", type=int, default=1234)
p.add_argument("--repeat", type=int, default=1)
p.add_argument("--worker-phases", default="")
a = p.parse_args()
cases = json.load(open(a.cases))["cases"]
phases = [int(x) for x in a.worker_phases.split(",") if x] or [a.workers] * a.repeat


def run(item):
    case, phase, wi, workers = item
    body = {
        "prompt": case["prompt_ids_off"],
        "model": "gemma4",
        "max_tokens": a.max_tokens,
        "temperature": 0,
        "stop": ["Question:", "<eos>"],
        "seed": a.seed,
    }
    t = time.time()
    r = requests.post(
        f"http://127.0.0.1:{a.port}/v1/completions", json=body, timeout=3600
    )
    r.raise_for_status()
    d = r.json()
    ch = d["choices"][0]
    return {
        "key": case["key"],
        "phase_index": phase,
        "within_phase_index": wi,
        "phase_workers": workers,
        "subject": case["subject"],
        "doc_id": case["doc_id"],
        "target": case["target"],
        "prompt_ids": case["prompt_ids_off"],
        "prompt_tokens": len(case["prompt_ids_off"]),
        "request_body": body,
        "completion": ch.get("text", ""),
        "finish_reason": ch.get("finish_reason"),
        "usage": d.get("usage"),
        "elapsed_s": round(time.time() - t, 3),
        "response": d,
    }


rows = []
for phase, workers in enumerate(phases):
    batch = [(case, phase, wi, workers) for wi, case in enumerate(cases)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        rows.extend(pool.map(run, batch))
for x in rows:
    print(
        x["phase_index"],
        x["phase_workers"],
        x["key"],
        x["finish_reason"],
        x["usage"],
        flush=True,
    )
out = {
    "mode": "lm_eval_completions_endpoint",
    "worker_phases": phases,
    "max_tokens": a.max_tokens,
    "seed": a.seed,
    "stop": ["Question:", "<eos>"],
    "tokenized_requests": True,
    "proxy_batch_unwrap": "one-element prompt id batch to prompt ids",
    "rows": rows,
}
pathlib.Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
print("wrote", a.out, "rows", len(rows))
