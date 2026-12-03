#!/usr/bin/env python3
"""Capture deterministic A/C generations and preserve raw token IDs where available."""

import argparse, json, time
from pathlib import Path
import requests

p = argparse.ArgumentParser()
p.add_argument("--arm", choices=["a", "c"], required=True)
p.add_argument("--port", type=int, required=True)
p.add_argument("--out", required=True)
p.add_argument(
    "--inputs", default="/data/sglang-hicache/gemma4-12b/runs/t0211/fixed-inputs.json"
)
p.add_argument("--limit", type=int, default=16)
p.add_argument("--indices", default=None, help="comma-separated fixture indices")
p.add_argument(
    "--prefix-len",
    type=int,
    default=None,
    help="teacher-force this many generated tokens",
)
p.add_argument(
    "--capture-full-logits",
    action="store_true",
    help="SGLang diagnostic-only instrumentation required",
)
a = p.parse_args()
data = json.load(open(a.inputs))
cases = (
    data["items"][: a.limit]
    if a.indices is None
    else [data["items"][int(i)] for i in a.indices.split(",")]
)
s = requests.Session()
out = {"arm": a.arm, "inputs": a.inputs, "cases": []}
for i, x in enumerate(cases):
    ids = x["token_ids"]
    if a.prefix_len is not None:
        raise ValueError("teacher-forced capture is implemented by t0212_capture_logits.py")
    start = time.time()
    if a.arm == "a":
        body = {
            "prompt": ids,
            "n_predict": 1024,
            "temperature": 0,
            "top_k": 1,
            "n_probs": 1,
            "return_tokens": True,
            "cache_prompt": False,
            "id_slot": 0,
        }
        url = f"http://127.0.0.1:{a.port}/completion"
    else:
        body = {
            "input_ids": ids,
            "sampling_params": {"temperature": 0, "top_p": 1, "max_new_tokens": 1024},
            "return_token_ids": True,
            "return_logprob": True,
            "logprob_start_len": len(ids) - 1,
            "top_logprobs_num": 1,
            "return_text_in_logprobs": False,
        }
        url = f"http://127.0.0.1:{a.port}/generate"
    r = s.post(url, json=body, timeout=1800)
    r.raise_for_status()
    d = r.json()
    if a.arm == "a":
        row = {
            "subject": x["subject"],
            "doc_id": x["doc_id"],
            "question_id": x["question_id"],
            "prompt_ids": ids,
            "output_ids": d.get("tokens"),
            "finish_reason": d.get("stop_type"),
            "stopping_word": d.get("stopping_word"),
            "text": d.get("content"),
            "raw": d,
        }
    else:
        m = d.get("meta_info", {})
        row = {
            "subject": x["subject"],
            "doc_id": x["doc_id"],
            "question_id": x["question_id"],
            "prompt_ids": ids,
            "output_ids": d.get("output_ids", m.get("output_ids")),
            "finish_reason": m.get("finish_reason"),
            "stop_reason": m.get("stop_reason"),
            "text": d.get("text"),
            "raw": d,
        }
    if row["output_ids"] is None:
        raise RuntimeError(
            f"No output token IDs: {a.arm} case={i} response keys={list(d)}"
        )
    row["elapsed_s"] = round(time.time() - start, 3)
    out["cases"].append(row)
    print(
        a.arm,
        x["subject"],
        x["doc_id"],
        "prompt",
        len(ids),
        "output",
        len(row["output_ids"]),
        "finish",
        row.get("finish_reason"),
        flush=True,
    )
Path(a.out).write_text(json.dumps(out))
