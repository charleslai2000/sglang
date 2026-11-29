#!/usr/bin/env python3
"""Full-model A/B client: same prompts against one served arm, records everything
needed to compare two arms position by position.

For each prompt it captures the greedy output ids, the logprob of every token the
model scored (``input_token_logprobs`` covers the prompt, ``output_token_logprobs``
the generation) and the top-k alternatives, so two arms can be compared without a
bespoke logits driver and without trusting a single BOS token.

Usage: t017_ab_client.py <port> <out.json> [arm-name]
"""

from __future__ import annotations

import json
import sys
import time

import requests
from transformers import AutoTokenizer

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
FILLER = (
    "The printing press changed who could read: carved blocks, movable metal type, "
    "the steam press and the digital press each widened the audience for text. "
)

CHAT_PROMPTS = [
    "The capital of France is",
    "Name the largest planet in the solar system.",
    "Summarise what a KV cache does in one sentence.",
    "Write two sentences about the sea at night.",
]


def chat_ids(tok, prompt: str) -> list[int]:
    ids = tok.apply_chat_template(
        [{"role": "user", "content": prompt}], add_generation_prompt=True, tokenize=True
    )
    return list(ids["input_ids"] if hasattr(ids, "keys") else ids)


def medium_ids(tok, target: int = 256) -> list[int]:
    text = FILLER * (target // 20 + 1)
    ids = tok.apply_chat_template(
        [
            {
                "role": "user",
                "content": "Read this and answer in one word: what widened the audience?\n\n"
                + text,
            }
        ],
        add_generation_prompt=True,
        tokenize=True,
    )
    ids = list(ids["input_ids"] if hasattr(ids, "keys") else ids)
    return ids[:target]


def score(port: str, ids: list[int], max_new: int, full_logprobs: bool = True) -> dict:
    payload = {
        "input_ids": ids,
        "sampling_params": {"temperature": 0, "max_new_tokens": max_new},
        "return_logprob": True,
        "top_logprobs_num": 5,
    }
    if full_logprobs:
        payload["logprob_start_len"] = 0
    started = time.time()
    data = requests.post(
        f"http://127.0.0.1:{port}/generate", json=payload, timeout=1800
    ).json()
    if "error" in data:
        return {"error": str(data["error"])[:300]}
    meta = data.get("meta_info", {})
    return {
        "elapsed_s": round(time.time() - started, 3),
        "output_ids": data.get("output_ids"),
        "text": data.get("text", ""),
        "prompt_tokens": meta.get("prompt_tokens"),
        "input_logprobs": meta.get("input_token_logprobs"),
        "output_logprobs": meta.get("output_token_logprobs"),
        "top_logprobs": meta.get("output_top_logprobs")
        or meta.get("input_top_logprobs"),
    }


def main() -> None:
    port, out_path = sys.argv[1], sys.argv[2]
    arm = sys.argv[3] if len(sys.argv) > 3 else "unlabelled"
    tok = AutoTokenizer.from_pretrained(MODEL_DIR)
    results = {"arm": arm, "cases": {}}
    for index, prompt in enumerate(CHAT_PROMPTS):
        results["cases"][f"chat-{index}"] = score(port, chat_ids(tok, prompt), 24)
        print(
            f"chat-{index}: {results['cases'][f'chat-{index}'].get('text', '')[:60]!r}",
            flush=True,
        )
    results["cases"]["medium"] = score(port, medium_ids(tok), 16)
    print("medium:", results["cases"]["medium"].get("prompt_tokens"), flush=True)
    # Long sequence: greedy ids only (a full-vocabulary logits matrix over 1.5k
    # prompt tokens does not fit beside the target KV pools).
    results["cases"]["long"] = score(port, medium_ids(tok, 1536), 64, full_logprobs=False)
    print("long:", results["cases"]["long"].get("prompt_tokens"),
          (results["cases"]["long"].get("text") or "")[:60], flush=True)
    with open(out_path, "w") as handle:
        json.dump(results, handle)


if __name__ == "__main__":
    main()
