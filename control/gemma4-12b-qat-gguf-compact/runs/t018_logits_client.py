#!/usr/bin/env python3
"""T018: capture per-position logprobs for a frozen token sequence.

Same ids, same sampling params, same order for every arm; only the served
arithmetic differs. Saves exactly what the comparator needs.
"""

from __future__ import annotations

import json
import os
import sys
import time

import requests

IDS = os.environ.get(
    "T018_IDS", "/data/sglang-hicache/gemma4-12b/runs/t018-fixed-ids.json"
)
LENGTHS = [
    int(x) for x in os.environ.get("T018_LENGTHS", "64,256,512,1024,1600").split(",")
]
OUT = os.environ.get("T018_LOGITS_OUT", "")


def wait_health(port: int, timeout: float = 1800) -> requests.Session:
    deadline = time.time() + timeout
    session = requests.Session()
    while time.time() < deadline:
        try:
            if (
                session.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code
                == 200
            ):
                return session
        except requests.RequestException:
            pass
        time.sleep(2)
    raise SystemExit("server did not become healthy")


def main() -> None:
    port = int(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else OUT
    ids = json.load(open(IDS))["ids"]
    session = wait_health(port)
    results = {"ids_file": IDS, "ids_total": len(ids), "cases": {}}
    for length in LENGTHS:
        prompt = ids[:length]
        body = {
            "input_ids": prompt,
            "sampling_params": {"temperature": 0.0, "max_new_tokens": 8},
            "return_logprob": True,
            "logprob_start_len": 0,
            "top_logprobs_num": 5,
        }
        started = time.time()
        resp = session.post(
            f"http://127.0.0.1:{port}/generate", json=body, timeout=3600
        )
        payload = resp.json()
        meta = payload.get("meta_info", {})
        results["cases"][str(length)] = {
            "elapsed_s": round(time.time() - started, 3),
            "prompt_tokens": meta.get("prompt_tokens"),
            "cached_tokens": meta.get("cached_tokens"),
            "input_logprobs": meta.get("input_token_logprobs"),
            "input_top_logprobs": meta.get("input_top_logprobs"),
            "output_ids": meta.get("output_ids"),
            "output_logprobs": meta.get("output_token_logprobs"),
            "text": payload.get("text"),
            "error": payload.get("error"),
        }
        print(
            f"len={length} prompt={meta.get('prompt_tokens')} "
            f"t={results['cases'][str(length)]['elapsed_s']}s "
            f"text={(payload.get('text') or '')[:40]!r}",
            flush=True,
        )
    with open(out, "w") as handle:
        json.dump(results, handle)
    print("wrote", out)


if __name__ == "__main__":
    main()
