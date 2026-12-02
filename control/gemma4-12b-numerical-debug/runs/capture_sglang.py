#!/usr/bin/env python3
"""Capture exact-token SGLang teacher-forced logits, returning top-20 per sequence position."""

import argparse, json, time
from pathlib import Path
import requests

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--out", required=True)
p.add_argument("--max-new-tokens", type=int, default=32)
p.add_argument("--limit", type=int, default=0)
p.add_argument(
    "--inputs", default="/data/sglang-hicache/gemma4-12b/runs/t0211/fixed-inputs.json"
)
a = p.parse_args()
data = json.load(open(a.inputs))
s = requests.Session()
out = {"input_file": a.inputs, "cases": []}
items = data["items"][: a.limit] if a.limit else data["items"]
for x in items:
    ids = x["token_ids"]
    t = time.time()
    r = s.post(
        f"http://127.0.0.1:{a.port}/generate",
        json={
            "input_ids": ids,
            "sampling_params": {"temperature": 0, "top_p": 1, "max_new_tokens": a.max_new_tokens},
            "return_logprob": True,
            "logprob_start_len": len(ids) - 1,
            "top_logprobs_num": 20,
            "return_text_in_logprobs": False,
        },
        timeout=1800,
    )
    r.raise_for_status()
    d = r.json()
    m = d.get("meta_info", {})
    row = {
        "subject": x["subject"],
        "doc_id": x["doc_id"],
        "question_id": x["question_id"],
        "elapsed_s": round(time.time() - t, 3),
        "prompt_tokens": m.get("prompt_tokens"),
        "cached_tokens": m.get("cached_tokens"),
        "input_token_logprobs": m.get("input_token_logprobs"),
        "input_top_logprobs": m.get("input_top_logprobs"),
        "output_ids": m.get("output_ids"),
        "output_token_logprobs": m.get("output_token_logprobs"),
        "output_top_logprobs": m.get("output_top_logprobs"),
        "text": d.get("text"),
        "error": d.get("error"),
    }
    if row["prompt_tokens"] != len(ids):
        raise RuntimeError(
            f"prompt token mismatch {x['subject']} {row['prompt_tokens']}!={len(ids)}"
        )
    out["cases"].append(row)
    print(
        x["subject"],
        x["doc_id"],
        "prompt",
        row["prompt_tokens"],
        "cached",
        row["cached_tokens"],
        "s",
        row["elapsed_s"],
        flush=True,
    )
Path(a.out).write_text(json.dumps(out))
