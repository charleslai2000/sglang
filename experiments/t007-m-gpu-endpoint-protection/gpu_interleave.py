#!/usr/bin/env python3
"""Small real-Scheduler overlap check for T007-M endpoint protection."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import pickle
import time
import urllib.request
import uuid
from pathlib import Path


BASE = Path("/data/tmp/T007/T007-J-20261217/fixtures")
URL = "http://127.0.0.1:31802"


def post(route: str, payload: dict | None = None) -> dict:
    request = urllib.request.Request(
        URL + route,
        data=json.dumps(payload or {}).encode(),
        headers={"Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=300) as response:
        body = response.read()
    if not body:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"text": body.decode(errors="replace")}


def generate(prompt: list[int], *, max_new_tokens: int, request_id: str) -> dict:
    started = time.monotonic()
    response = post(
        "/generate",
        {
            "rid": request_id,
            "input_ids": prompt,
            "sampling_params": {
                "temperature": 0.0,
                "top_k": 1,
                "max_new_tokens": max_new_tokens,
                "ignore_eos": True,
            },
            "return_logprob": True,
            "stream": False,
        },
    )
    meta = response.get("meta_info", {})
    output_rows = meta.get("output_token_logprobs") or []
    output_ids = [int(row[1]) for row in output_rows]
    if len(output_ids) != max_new_tokens:
        raise RuntimeError(f"expected {max_new_tokens} output IDs, got {len(output_ids)}")
    output_hash = hashlib.sha256(",".join(map(str, output_ids)).encode()).hexdigest()
    return {
        "rid": request_id,
        "prompt_tokens": len(prompt),
        "response_id": meta.get("id"),
        "cached_tokens": meta.get("cached_tokens"),
        "output_sha256": output_hash,
        "latency_seconds": time.monotonic() - started,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-new-tokens", type=int, default=64)
    args = parser.parse_args()

    fixture_path = BASE / "E-mechanism.pkl"
    fixture = pickle.loads(fixture_path.read_bytes())["fixture"][0]
    prompt = list(fixture["prompt"])
    post("/flush_cache")
    started = time.monotonic()
    request_ids = [str(uuid.uuid4()) for _ in range(3)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                generate,
                prompt,
                max_new_tokens=args.max_new_tokens,
                request_id=request_ids[idx],
            )
            for idx in range(2)
        ]
        overlap_results = [future.result() for future in futures]
    warm = generate(
        prompt, max_new_tokens=args.max_new_tokens, request_id=request_ids[2]
    )
    flush_result = post("/flush_cache")
    result = {
        "fixture_prompt_sha256": fixture["prompt_sha"],
        "prompt_tokens": len(prompt),
        "concurrent_requests": overlap_results,
        "post_overlap_repeat": warm,
        "flush_result": flush_result,
        "wall_seconds": time.monotonic() - started,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
