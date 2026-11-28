#!/usr/bin/env python3
"""Correctness / capacity client for the Gemma4 12B service.

Actions (comma separated via argv[3]):
  chat      four greedy chat probes (deterministic, for graph-vs-eager parity)
  long      32K-token chat request, records TTFT/total and the answer prefix
  c32       32 concurrent independent 32K-context requests, records success/failure
  gen       one 256-token greedy generation (throughput sanity)

Usage: t016_client.py <port> <out.json> <actions>
"""

from __future__ import annotations

import concurrent.futures
import json
import sys
import time

import requests
from transformers import AutoTokenizer

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
CHAT_PROBES = [
    "The capital of France is",
    "Name the largest planet in the solar system.",
    "1+1=",
    "Write one sentence about the sea.",
]

FILLER = (
    "The history of the printing press begins with carved wooden blocks in East Asia "
    "and continues through movable metal type, the industrial steam press, and the "
    "modern digital press. Each stage changed who could read and what could be "
    "published, and each one left traces in the surviving books. "
)


def chat_payload(
    tok, prompt: str, max_new: int = 32, extra: dict | None = None
) -> dict:
    ids = tok.apply_chat_template(
        [{"role": "user", "content": prompt}], add_generation_prompt=True, tokenize=True
    )
    ids = list(ids["input_ids"] if hasattr(ids, "keys") else ids)
    payload = {
        "input_ids": ids,
        "sampling_params": {"temperature": 0, "max_new_tokens": max_new},
    }
    if extra:
        payload.update(extra)
    return payload


def long_prompt(tok, target_tokens: int) -> list[int]:
    text = (
        "Read the following background material and answer the question at the end.\n\n"
        + FILLER * 640
        + "\n\nQuestion: what did the printing press change? Answer in one sentence."
    )
    ids = tok.apply_chat_template(
        [{"role": "user", "content": text}], add_generation_prompt=True, tokenize=True
    )
    ids = list(ids["input_ids"] if hasattr(ids, "keys") else ids)
    return ids[-target_tokens:] if len(ids) > target_tokens else ids


def post(port: str, payload: dict, timeout: int = 1800) -> dict:
    started = time.time()
    resp = requests.post(
        f"http://127.0.0.1:{port}/generate", json=payload, timeout=timeout
    )
    elapsed = time.time() - started
    data = resp.json()
    if isinstance(data, dict) and "error" in data:
        return {"error": str(data["error"])[:200], "elapsed_s": round(elapsed, 3)}
    meta = data.get("meta_info", {})
    return {
        "elapsed_s": round(elapsed, 3),
        "text": data.get("text", ""),
        "completion_tokens": meta.get("completion_tokens"),
        "prompt_tokens": meta.get("prompt_tokens"),
        "ttft_s": (
            round(meta["first_token_latency_ms"] / 1000.0, 3)
            if isinstance(meta.get("first_token_latency_ms"), (int, float))
            else None
        ),
    }


def main() -> None:
    port, out_path, actions = sys.argv[1], sys.argv[2], sys.argv[3]
    actions = set(actions.split(","))
    tok = AutoTokenizer.from_pretrained(MODEL_DIR)
    out: dict = {"actions": sorted(actions)}

    if "chat" in actions:
        out["chat"] = [post(port, chat_payload(tok, p)) for p in CHAT_PROBES]
        print("chat:", [c["text"][:40] for c in out["chat"]], flush=True)

    if "gen" in actions:
        out["gen"] = post(port, chat_payload(tok, "Explain photosynthesis.", 256))
        print("gen tokens:", out["gen"]["completion_tokens"], flush=True)

    if "long" in actions:
        ids = long_prompt(tok, 30720)
        out["long"] = {"prompt_tokens": len(ids)}
        out["long"].update(
            post(
                port,
                {
                    "input_ids": ids,
                    "sampling_params": {"temperature": 0, "max_new_tokens": 48},
                },
            )
        )
        print(
            "long:",
            out["long"]["prompt_tokens"],
            "->",
            out["long"]["text"][:80],
            flush=True,
        )

    if "c32" in actions:
        ids = long_prompt(tok, 30720)
        payload = {
            "input_ids": ids,
            "sampling_params": {"temperature": 0, "max_new_tokens": 16},
        }
        started = time.time()
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
            futures = [pool.submit(post, port, payload) for _ in range(32)]
            for fut in concurrent.futures.as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception as exc:  # noqa: BLE001 - record failures
                    results.append({"error": f"{type(exc).__name__}: {exc}"})
        out["c32"] = {
            "requests": len(results),
            "ok": sum(1 for r in results if "error" not in r),
            "errors": [r["error"] for r in results if "error" in r][:5],
            "wall_s": round(time.time() - started, 2),
            "prompt_tokens": len(ids),
            "completion_tokens": sum(r.get("completion_tokens") or 0 for r in results),
        }
        print("c32:", out["c32"], flush=True)

    with open(out_path, "w") as handle:
        json.dump(out, handle, indent=1)


if __name__ == "__main__":
    main()
