#!/usr/bin/env python3
"""Minimal correctness probe: chat-templated prompts through the running service.

Usage: probe_client.py <port> <out.json> [prompt ...]
"""

from __future__ import annotations

import json
import sys

import requests
from transformers import AutoTokenizer

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
PROMPTS = [
    "The capital of France is",
    "Name the largest planet in the solar system.",
    "1+1=",
    "Write one sentence about the sea.",
]


def main() -> None:
    port = sys.argv[1]
    out_path = sys.argv[2]
    prompts = sys.argv[3:] or PROMPTS
    tok = AutoTokenizer.from_pretrained(MODEL_DIR)
    results = []
    for prompt in prompts:
        ids = tok.apply_chat_template(
            [{"role": "user", "content": prompt}],
            add_generation_prompt=True,
            tokenize=True,
        )
        ids = list(ids["input_ids"] if hasattr(ids, "keys") else ids)
        payload = {
            "input_ids": ids,
            "sampling_params": {"temperature": 0, "max_new_tokens": 32},
        }
        resp = requests.post(
            f"http://127.0.0.1:{port}/generate", json=payload, timeout=600
        ).json()
        text = resp.get("text", "")
        results.append(
            {
                "prompt": prompt,
                "prompt_tokens": len(ids),
                "completion_tokens": resp.get("meta_info", {}).get("completion_tokens"),
                "text": text,
            }
        )
        print(f"[{prompt[:40]!r}] -> {text[:160]!r}", flush=True)
    with open(out_path, "w") as handle:
        json.dump(results, handle, indent=1)


if __name__ == "__main__":
    main()
