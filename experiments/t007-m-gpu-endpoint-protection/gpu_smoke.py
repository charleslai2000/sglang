#!/usr/bin/env python3
"""Small real-model smoke for T007-M cache hits and actual-output history."""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import time
import urllib.request
from pathlib import Path


BASE = Path("/data/tmp/T007/T007-J-20261217/fixtures")
URL = "http://127.0.0.1:31802"
OUT = Path(
    "control/sglang-1.0-gemma4-12b-t007-m-gpu-endpoint-protection/"
    "runs/adapter-pair-20261217T211600Z/gpu-smoke.json"
)
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def digest(tokens: list[int]) -> str:
    return hashlib.sha256(",".join(map(str, tokens)).encode()).hexdigest()


def post(route: str, payload: dict | None = None) -> dict:
    req = urllib.request.Request(
        URL + route,
        data=json.dumps(payload or {}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with HTTP.open(req, timeout=300) as response:
        body = response.read()
    if not body:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"text": body.decode(errors="replace")}


def flush() -> dict:
    return post("/flush_cache")


def generate(prompt: list[int]) -> dict:
    started = time.monotonic()
    result = post(
        "/generate",
        {
            "input_ids": prompt,
            "sampling_params": {
                "temperature": 0.0,
                "top_k": 1,
                "max_new_tokens": 256,
                "ignore_eos": True,
            },
            "return_logprob": True,
            "stream": False,
        },
    )
    meta = result.get("meta_info", {})
    token_logs = meta.get("output_token_logprobs") or []
    output_ids = [int(row[1]) for row in token_logs]
    if len(output_ids) != 256:
        raise RuntimeError(f"generation returned {len(output_ids)} output token IDs")
    return {
        "output_ids": output_ids,
        "output_sha256": digest(output_ids),
        "prompt_tokens": meta.get("prompt_tokens"),
        "cached_tokens": meta.get("cached_tokens"),
        "latency_seconds": time.monotonic() - started,
        "output_token_logprobs": [float(row[0]) for row in token_logs],
    }


def load_condition(condition: str) -> list[dict]:
    path = BASE / f"{condition}-mechanism.pkl"
    return pickle.loads(path.read_bytes())["fixture"]


def run_pair(condition: str) -> dict:
    """Compare identical cold and cached inputs before testing round chains."""
    fixture = load_condition(condition)[0]
    flush()
    cold = generate(fixture["prompt"])
    warm = generate(fixture["prompt"])
    different = [
        i
        for i, (left, right) in enumerate(zip(cold["output_ids"], warm["output_ids"]))
        if left != right
    ]
    logprob_deltas = [
        abs(a - b)
        for a, b in zip(cold["output_token_logprobs"], warm["output_token_logprobs"])
    ]
    flush()
    cold_repeat = generate(fixture["prompt"])
    cold_repeat_differences = [
        i
        for i, (left, right) in enumerate(
            zip(cold["output_ids"], cold_repeat["output_ids"])
        )
        if left != right
    ]
    result = {
        "condition": condition,
        "prompt_sha256": fixture["prompt_sha"],
        "prompt_tokens": len(fixture["prompt"]),
        "cold_cached_tokens": cold["cached_tokens"],
        "warm_cached_tokens": warm["cached_tokens"],
        "cold_output_sha256": cold["output_sha256"],
        "warm_output_sha256": warm["output_sha256"],
        "greedy_output_ids_equal": not different
        and len(cold["output_ids"]) == len(warm["output_ids"]),
        "different_output_tokens": len(different)
        + abs(len(cold["output_ids"]) - len(warm["output_ids"])),
        "first_difference": (
            {
                "index": different[0],
                "cold_id": cold["output_ids"][different[0]],
                "warm_id": warm["output_ids"][different[0]],
            }
            if different
            else None
        ),
        "max_abs_output_token_logprob_delta": max(logprob_deltas, default=0.0),
        "cold_first_token_logprob": cold["output_token_logprobs"][0],
        "warm_first_token_logprob": warm["output_token_logprobs"][0],
        "cold_repeat_output_sha256": cold_repeat["output_sha256"],
        "cold_repeat_greedy_ids_equal": not cold_repeat_differences
        and len(cold["output_ids"]) == len(cold_repeat["output_ids"]),
        "cold_repeat_different_tokens": len(cold_repeat_differences)
        + abs(len(cold["output_ids"]) - len(cold_repeat["output_ids"])),
        "cold_repeat_max_abs_logprob_delta": max(
            (
                abs(a - b)
                for a, b in zip(
                    cold["output_token_logprobs"],
                    cold_repeat["output_token_logprobs"],
                )
            ),
            default=0.0,
        ),
        "cold_repeat_first_token_logprob": cold_repeat["output_token_logprobs"][0],
        "cold_seconds": cold["latency_seconds"],
        "warm_seconds": warm["latency_seconds"],
        "cold_repeat_seconds": cold_repeat["latency_seconds"],
    }
    flush()
    return result


def run_condition(condition: str, *, continue_after_divergence: bool = False) -> dict:
    fixture = load_condition(condition)
    if len(fixture) != 3:
        raise RuntimeError(f"{condition} mechanism fixture has {len(fixture)} requests")
    flush()

    # Cold/warm output-token comparison, isolated from the three-turn sequence.
    cold = generate(fixture[0]["prompt"])
    warm = generate(fixture[0]["prompt"])
    correct = cold["output_ids"] == warm["output_ids"]
    logprob_deltas = [
        abs(a - b)
        for a, b in zip(cold["output_token_logprobs"], warm["output_token_logprobs"])
    ]
    cold_warm = {
        "prompt_sha256": fixture[0]["prompt_sha"],
        "prompt_tokens": len(fixture[0]["prompt"]),
        "cold_cached_tokens": cold["cached_tokens"],
        "warm_cached_tokens": warm["cached_tokens"],
        "cold_output_sha256": cold["output_sha256"],
        "warm_output_sha256": warm["output_sha256"],
        "greedy_output_ids_equal": correct,
        "max_abs_output_token_logprob_delta": max(logprob_deltas, default=0.0),
        "cold_seconds": cold["latency_seconds"],
        "warm_seconds": warm["latency_seconds"],
    }
    if not correct and not continue_after_divergence:
        raise RuntimeError(f"{condition} cold/warm greedy output diverged")

    flush()
    prompts = [list(fixture[0]["prompt"])]
    outputs = []
    rows = []
    for idx in range(3):
        result = generate(prompts[idx])
        outputs.append(result["output_ids"])
        rows.append(
            {
                "round": idx,
                "prompt_tokens": len(prompts[idx]),
                "fixture_prompt_sha256": fixture[idx]["prompt_sha"],
                "submitted_prompt_sha256": digest(prompts[idx]),
                "submitted_matches_frozen_fixture": (
                    prompts[idx] == fixture[idx]["prompt"]
                ),
                "output_sha256": result["output_sha256"],
                "cached_tokens": result["cached_tokens"],
                "latency_seconds": result["latency_seconds"],
            }
        )
        if idx < 2:
            if condition == "E":
                # E keeps the frozen simulated history in the next prompt.
                prompts.append(list(fixture[idx + 1]["prompt"]))
            else:
                # F substitutes the actual model output for the simulated
                # history, so D can be tested against genuinely submitted IDs.
                prev_fixture = fixture[idx]["prompt"]
                next_fixture = fixture[idx + 1]["prompt"]
                new_input_start = len(prev_fixture) + len(fixture[idx]["output"])
                prompts.append(
                    prompts[idx]
                    + outputs[idx]
                    + list(next_fixture[new_input_start:])
                )

    flush_result = flush()
    return {
        "condition": condition,
        "cold_warm": cold_warm,
        "rounds": rows,
        "flush_result": flush_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pair-only", action="store_true")
    parser.add_argument(
        "--continue-after-divergence",
        action="store_true",
        help="record a cold/warm mismatch and continue the diagnostic history chain",
    )
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.pair_only:
        result = {"pair": run_pair("E")}
        args.output.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        return
    result = {}
    for condition in ("E", "F"):
        result[condition] = run_condition(
            condition, continue_after_divergence=args.continue_after_divergence
        )
        args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
