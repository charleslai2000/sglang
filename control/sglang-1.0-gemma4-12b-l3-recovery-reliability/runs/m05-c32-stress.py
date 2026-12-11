#!/usr/bin/env python3
"""Bounded c32 L3 stress: fixed prompts, repeated rounds, optional faults.

The service is expected to be alive on ``port``. Each round sends 32 requests
with one shared 384-token prefix and a unique 128-token suffix, then records
the round's storage/H2D/recompute attribution. ``/flush_cache`` before a round
clears L1/L2 but not L3, so the round must restore through storage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from transformers import AutoTokenizer

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
CONCURRENCY = 32
SHARED_TOKENS = 384
SUFFIX_TOKENS = 128
TOTAL_TOKENS = SHARED_TOKENS + SUFFIX_TOKENS
METRICS = (
    "sglang:prompt_tokens_histogram_sum",
    "sglang:uncached_prompt_tokens_histogram_sum",
    "sglang:storage_prefetch_hit_tokens_total",
    "sglang:prefetched_tokens_total",
    "sglang:backuped_tokens_total",
    "sglang:cache_hit_rate",
)
LOAD_BACK = "sglang:load_back_tokens_total"


def _sha(ids: list[int]) -> str:
    return hashlib.sha256(struct.pack(f"<{len(ids)}q", *ids)).hexdigest()


def _metric_values(text: str) -> dict[str, float]:
    totals: dict[str, float] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        name, _, value = line.rpartition(" ")
        if not name:
            continue
        # Prometheus labels are part of the sample name; strip them before
        # matching the counter family.
        name = name.split("{", 1)[0]
        try:
            number = float(value)
        except ValueError:
            continue
        if name.startswith(LOAD_BACK):
            key = LOAD_BACK
        elif name in METRICS:
            key = name
        else:
            continue
        totals[key] = totals.get(key, 0.0) + number
    return totals


def _metrics(session: requests.Session, port: int) -> str:
    response = session.get(f"http://127.0.0.1:{port}/metrics", timeout=30)
    response.raise_for_status()
    return response.text


def _wait_healthy(port: int, timeout_s: int = 1200) -> requests.Session:
    deadline = time.monotonic() + timeout_s
    session = requests.Session()
    while time.monotonic() < deadline:
        try:
            response = session.get(
                f"http://127.0.0.1:{port}/health_generate", timeout=3
            )
            if response.status_code == 200:
                return session
        except requests.RequestException:
            pass
        time.sleep(2)
    raise TimeoutError(f"server on {port} did not become healthy")


def _prompts(tokenizer) -> list[list[int]]:
    bos = tokenizer.bos_token_id
    if bos is None:
        raise RuntimeError("tokenizer has no BOS")
    span = len(tokenizer) - 2
    shared_seed = 424242
    shared = [bos] + [
        ((shared_seed * 7919 + i * 104729) % span) + 1
        for i in range(SHARED_TOKENS - 1)
    ]
    prompts = []
    for index in range(CONCURRENCY):
        suffix = [
            ((index * 7919 + 1729 + i * 104729) % span) + 1
            for i in range(SUFFIX_TOKENS)
        ]
        ids = shared + suffix
        if tokenizer.eos_token_id in ids or tokenizer.pad_token_id in ids:
            raise RuntimeError("generated prompt contains a reserved token")
        prompts.append(ids)
    # The shared prefix is real and each suffix is distinct.
    prefixes = {tuple(ids[:SHARED_TOKENS]) for ids in prompts}
    if len(prefixes) != 1 or len({tuple(ids) for ids in prompts}) != CONCURRENCY:
        raise RuntimeError("prompt construction lost the shared prefix")
    return prompts


def _generate(
    session: requests.Session, port: int, ids: list[int], tag: str, timeout: float
) -> dict:
    started = time.monotonic()
    try:
        response = session.post(
            f"http://127.0.0.1:{port}/generate",
            json={
                "input_ids": ids,
                "sampling_params": {
                    "temperature": 0.0,
                    "max_new_tokens": 1,
                    "ignore_eos": True,
                },
            },
            timeout=timeout,
        )
        payload = response.json()
    except Exception as error:  # noqa: BLE001 - the round records the failure
        return {
            "tag": tag,
            "error": f"{type(error).__name__}: {error}",
            "elapsed_s": round(time.monotonic() - started, 3),
        }
    if response.status_code != 200 or payload.get("error"):
        return {
            "tag": tag,
            "status": response.status_code,
            "error": payload.get("error") or payload,
            "elapsed_s": round(time.monotonic() - started, 3),
        }
    meta = payload.get("meta_info", {})
    return {
        "tag": tag,
        "status": response.status_code,
        "elapsed_s": round(time.monotonic() - started, 3),
        "first_token_latency_s": meta.get("first_token_latency"),
        "prompt_tokens": meta.get("prompt_tokens"),
        "cached_tokens": meta.get("cached_tokens"),
        "cached_tokens_details": meta.get("cached_tokens_details"),
        "output_ids": payload.get("output_ids"),
    }


def _flush(session: requests.Session, port: int) -> None:
    response = session.post(
        f"http://127.0.0.1:{port}/flush_cache", params={"timeout": 120}, timeout=180
    )
    response.raise_for_status()
    # The endpoint returns an empty body on success in this build; parse only
    # when a body is present so a 200 is not mistaken for a client failure.
    text = response.text.strip()
    if text:
        # Some builds answer with a plain-text success message, others with a
        # JSON object. Only a parsed success=False is a failure.
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        if isinstance(payload, dict) and not payload.get("success", True):
            raise RuntimeError(f"/flush_cache failed: {payload}")


def _wait_backup_settled(session: requests.Session, port: int, timeout_s: int = 60) -> None:
    deadline = time.monotonic() + timeout_s
    last = None
    stable_since = None
    while time.monotonic() < deadline:
        current = _metric_values(_metrics(session, port)).get(
            "sglang:backuped_tokens_total", 0.0
        )
        if current == last:
            stable_since = stable_since or time.monotonic()
            if time.monotonic() - stable_since >= 3:
                return
        else:
            stable_since = None
        last = current
        time.sleep(1)


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((len(ordered) - 1) * q)))
    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", required=True)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--first-round", type=int, default=1)
    parser.add_argument("--flush-before-each", action="store_true")
    parser.add_argument("--request-timeout", type=float, default=300.0)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR, trust_remote_code=True)
    prompts = _prompts(tokenizer)
    session = _wait_healthy(args.port)
    summary = {
        "phase": args.phase,
        "port": args.port,
        "concurrency": CONCURRENCY,
        "shared_tokens": SHARED_TOKENS,
        "suffix_tokens": SUFFIX_TOKENS,
        "prompt_sha256": [_sha(ids) for ids in prompts],
        "rounds": [],
    }
    # A cross-regime output difference (no-cache vs 511-token storage hit) is
    # not a cache-correctness verdict: the prefill shape and FP8 reductions
    # differ. Compare exact outputs only when the request sees the same hit
    # regime; log the cross-regime differences separately.
    expected_outputs: dict[int, tuple[list[int], tuple]] = {}
    for offset in range(args.rounds):
        round_number = args.first_round + offset
        if args.flush_before_each or offset > 0:
            # Let the previous round's write-through backups settle before
            # flushing; /flush_cache resets the pool only when fully idle.
            _wait_backup_settled(session, args.port)
            _flush(session, args.port)
        before_text = _metrics(session, args.port)
        before = _metric_values(before_text)
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
            results = list(
                pool.map(
                    lambda pair: _generate(
                        session,
                        args.port,
                        pair[1],
                        f"r{round_number}-c{pair[0]}",
                        args.request_timeout,
                    ),
                    enumerate(prompts),
                )
            )
        elapsed = round(time.monotonic() - started, 3)
        after = _metric_values(_metrics(session, args.port))
        errors = [item for item in results if item.get("error")]
        outputs_stable = True
        cross_regime_diffs = []
        for index, item in enumerate(results):
            output = item.get("output_ids")
            if output is None:
                continue
            regime = (
                item.get("cached_tokens"),
                tuple(sorted((item.get("cached_tokens_details") or {}).items())),
            )
            previous = expected_outputs.get(index)
            if previous is None:
                expected_outputs[index] = (output, regime)
            elif previous[1] == regime:
                if output != previous[0]:
                    outputs_stable = False
            else:
                cross_regime_diffs.append(
                    {
                        "tag": item.get("tag"),
                        "previous_output": previous[0],
                        "previous_regime": previous[1],
                        "output": output,
                        "regime": regime,
                    }
                )
                expected_outputs[index] = (output, regime)
        deltas = {
            name: round(after.get(name, 0.0) - before.get(name, 0.0), 3)
            for name in (*METRICS, LOAD_BACK)
        }
        ttfts = [
            float(item["first_token_latency_s"])
            for item in results
            if item.get("first_token_latency_s") is not None
        ]
        round_summary = {
            "round": round_number,
            "phase": args.phase,
            "elapsed_s": elapsed,
            "requests": len(results),
            "errors": len(errors),
            "error_samples": errors[:3],
            "outputs_stable": outputs_stable,
            "cross_regime_output_diffs": cross_regime_diffs,
            "metrics": deltas,
            "first_token_latency_s": {
                "p50": round(statistics.median(ttfts), 4) if ttfts else None,
                "p95": _percentile(ttfts, 0.95),
                "max": round(max(ttfts), 4) if ttfts else None,
            },
            "results": results,
        }
        summary["rounds"].append(round_summary)
        args.out.joinpath(f"{args.phase}-round-{round_number}.json").write_text(
            json.dumps(round_summary, indent=2) + "\n"
        )
        print(json.dumps({k: v for k, v in round_summary.items() if k != "results"}), flush=True)
        if errors:
            raise SystemExit(f"round {round_number} had {len(errors)} failed requests")
        if not outputs_stable:
            raise SystemExit(f"round {round_number} changed a greedy output")
    args.out.joinpath(f"{args.phase}-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                "phase": args.phase,
                "rounds": [
                    {
                        "round": item["round"],
                        "errors": item["errors"],
                        "storage_hit": item["metrics"].get(
                            "sglang:storage_prefetch_hit_tokens_total"
                        ),
                        "prefetched": item["metrics"].get(
                            "sglang:prefetched_tokens_total"
                        ),
                        "load_back": item["metrics"].get(LOAD_BACK),
                        "recompute": item["metrics"].get(
                            "sglang:uncached_prompt_tokens_histogram_sum"
                        ),
                    }
                    for item in summary["rounds"]
                ],
                "out": str(args.out),
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    sys.exit(main())
