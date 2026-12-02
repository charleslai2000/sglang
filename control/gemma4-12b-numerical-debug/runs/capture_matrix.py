#!/usr/bin/env python3
"""Run fresh c1/c32 eager/graph SGLang cells on the same frozen token sequences."""

import argparse, json, time
from pathlib import Path
import requests

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--out", required=True)
p.add_argument(
    "--inputs",
    default="/data/sglang-hicache/gemma4-12b/runs/t0211/fixed-sequences-4.json",
)
a = p.parse_args()
data = json.load(open(a.inputs))
sess = requests.Session()
out = {"input_file": a.inputs, "cells": []}
for x in data["items"]:
    ids = x["token_ids"][: x["prompt_token_count"]]
    start = time.time()
    r = sess.post(
        f"http://127.0.0.1:{a.port}/generate",
        json={
            "input_ids": ids,
            "sampling_params": {"temperature": 0, "top_p": 1, "max_new_tokens": 1},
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
    assert m.get("prompt_tokens") == len(ids), (
        x["subject"],
        m.get("prompt_tokens"),
        len(ids),
    )
    assert m.get("cached_tokens") == 0, (x["subject"], m.get("cached_tokens"))
    top = m.get("output_top_logprobs")
    assert top and top[0], (x["subject"], m.keys())
    out["cells"].append(
        {
            "subject": x["subject"],
            "doc_id": x["doc_id"],
            "question_id": x["question_id"],
            "prompt_tokens": m["prompt_tokens"],
            "cached_tokens": m["cached_tokens"],
            "top20": top[0],
            "elapsed_s": round(time.time() - start, 3),
        }
    )
    print(
        x["subject"],
        x["doc_id"],
        "prompt",
        len(ids),
        "elapsed",
        out["cells"][-1]["elapsed_s"],
        flush=True,
    )
Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
