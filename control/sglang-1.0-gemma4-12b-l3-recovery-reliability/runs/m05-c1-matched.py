#!/usr/bin/env python3
"""Matched-shape c1 L3 restore check: fresh prefill vs one-token restore.

Each of the 32 prompts is sent alone, so the fresh (512-token prefill) and
restored (511-token storage hit + 1-token prefill) paths differ only in where
the KV came from. A batch-shape change is not introduced between the two
passes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import time
from pathlib import Path

import requests
from transformers import AutoTokenizer

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
SHARED_TOKENS = 384
SUFFIX_TOKENS = 128
COUNT = 32


def _sha(ids):
    return hashlib.sha256(struct.pack(f"<{len(ids)}q", *ids)).hexdigest()


def _prompts(tokenizer):
    bos = tokenizer.bos_token_id
    span = len(tokenizer) - 2
    shared = [bos] + [
        ((424242 * 7919 + i * 104729) % span) + 1 for i in range(SHARED_TOKENS - 1)
    ]
    prompts = []
    for index in range(COUNT):
        prompts.append(
            shared
            + [
                ((index * 7919 + 1729 + i * 104729) % span) + 1
                for i in range(SUFFIX_TOKENS)
            ]
        )
    return prompts


def _wait_healthy(port, timeout_s=1200):
    deadline = time.monotonic() + timeout_s
    session = requests.Session()
    while time.monotonic() < deadline:
        try:
            if session.get(f"http://127.0.0.1:{port}/health_generate", timeout=3).status_code == 200:
                return session
        except requests.RequestException:
            pass
        time.sleep(2)
    raise TimeoutError("server did not become healthy")


def _generate(session, port, ids, timeout=300):
    started = time.monotonic()
    response = session.post(
        f"http://127.0.0.1:{port}/generate",
        json={
            "input_ids": ids,
            "sampling_params": {
                "temperature": 0.0,
                "max_new_tokens": 1,
                "ignore_eos": True,
            },
            "return_logprob": True,
            "top_logprobs_num": 5,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    meta = payload.get("meta_info", {})
    return {
        "elapsed_s": round(time.monotonic() - started, 3),
        "output_ids": payload.get("output_ids"),
        "cached_tokens": meta.get("cached_tokens"),
        "cached_tokens_details": meta.get("cached_tokens_details"),
        "first_token_latency_s": meta.get("first_token_latency"),
        "output_token_logprobs": meta.get("output_token_logprobs"),
    }


def _flush(session, port):
    response = session.post(
        f"http://127.0.0.1:{port}/flush_cache", params={"timeout": 120}, timeout=180
    )
    response.raise_for_status()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR, trust_remote_code=True)
    prompts = _prompts(tokenizer)
    session = _wait_healthy(args.port)

    fresh = []
    for index, ids in enumerate(prompts):
        item = _generate(session, args.port, ids)
        item["tag"] = f"fresh-{index}"
        item["prompt_sha256"] = _sha(ids)
        fresh.append(item)
        print("fresh", index, item["output_ids"], item["cached_tokens"], flush=True)

    # Let write-through backups settle before clearing L1/L2.
    time.sleep(15)
    _flush(session, args.port)

    restore = []
    for index, ids in enumerate(prompts):
        item = _generate(session, args.port, ids)
        item["tag"] = f"restore-{index}"
        item["prompt_sha256"] = _sha(ids)
        restore.append(item)
        print("restore", index, item["output_ids"], item["cached_tokens"], flush=True)

    diffs = []
    stable = True
    for index, (left, right) in enumerate(zip(fresh, restore)):
        if left["output_ids"] != right["output_ids"]:
            stable = False
            diffs.append(
                {
                    "index": index,
                    "fresh": left,
                    "restore": right,
                }
            )
    verdict = {
        "count": COUNT,
        "fresh_cached_tokens": [item["cached_tokens"] for item in fresh],
        "restore_cached_tokens": [item["cached_tokens"] for item in restore],
        "restore_cached_details": [item["cached_tokens_details"] for item in restore],
        "outputs_stable": stable,
        "diff_count": len(diffs),
        "diffs": diffs,
        "fresh": fresh,
        "restore": restore,
    }
    (args.out / "matched-c1-verdict.json").write_text(json.dumps(verdict, indent=2) + "\n")
    print(
        json.dumps(
            {
                "outputs_stable": stable,
                "diff_count": len(diffs),
                "restore_cached_tokens": verdict["restore_cached_tokens"],
                "diff_indexes": [d["index"] for d in diffs],
            },
            indent=2,
        ),
        flush=True,
    )
    raise SystemExit(0 if stable else 2)


if __name__ == "__main__":
    sys.exit(main())
