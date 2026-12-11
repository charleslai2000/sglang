#!/usr/bin/env python3
"""Prime and cold-restart probe for the native Gemma4 L1/L2/L3 baseline."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
import time
from pathlib import Path

import requests

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
METRICS = (
    "sglang:backuped_tokens_total",
    "sglang:storage_prefetch_hit_tokens_total",
    "sglang:prefetched_tokens_total",
    "sglang:load_back_tokens_total",
)


def _sha(ids: list[int]) -> str:
    return hashlib.sha256(struct.pack(f"<{len(ids)}q", *ids)).hexdigest()


def _prompt_ids(tokenizer, target_tokens: int, seed: int) -> list[int]:
    """Return stable, valid token IDs without slow long-string tokenization."""
    bos = tokenizer.bos_token_id
    if bos is None:
        raise RuntimeError("Gemma4 tokenizer has no BOS token")
    span = len(tokenizer) - 2
    ids = [bos] + [
        ((seed * 7919 + i * 104729) % span) + 1 for i in range(target_tokens - 1)
    ]
    if tokenizer.eos_token_id in ids or tokenizer.pad_token_id in ids:
        raise AssertionError("synthetic prompt includes a reserved special token")
    return ids


def _metrics(session: requests.Session, port: int) -> str:
    response = session.get(f"http://127.0.0.1:{port}/metrics", timeout=30)
    response.raise_for_status()
    return response.text


def _counter(text: str, name: str) -> float:
    total = 0.0
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        sample, _, value = line.rpartition(" ")
        sample_name = sample.split("{", 1)[0]
        if sample_name != name:
            continue
        try:
            total += float(value)
        except ValueError:
            continue
    return total


def _metrics_values(text: str) -> dict[str, float]:
    return {name: _counter(text, name) for name in METRICS}


def _wait_health(port: int, timeout_s: int) -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            response = session.get(
                f"http://127.0.0.1:{port}/health_generate", timeout=2
            )
            if response.status_code == 200:
                return session
        except requests.RequestException:
            pass
        time.sleep(2)
    raise TimeoutError(f"server on port {port} did not become healthy")


def _generate(session: requests.Session, port: int, ids: list[int], tag: str) -> dict:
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
        },
        timeout=1800,
    )
    payload = response.json()
    if response.status_code != 200 or payload.get("error"):
        raise RuntimeError(f"{tag} failed ({response.status_code}): {payload}")
    meta = payload.get("meta_info", {})
    return {
        "tag": tag,
        "request_tokens": len(ids),
        "input_sha256": _sha(ids),
        "elapsed_s": round(time.monotonic() - started, 3),
        "first_token_latency_s": meta.get("first_token_latency"),
        "prompt_tokens": meta.get("prompt_tokens"),
        "cached_tokens": meta.get("cached_tokens"),
        "cached_tokens_details": meta.get("cached_tokens_details"),
        "output_ids": payload.get("output_ids"),
        "error": payload.get("error"),
    }


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit(
            "usage: native-l3-probe.py <port> <prime|restore> <output.json>"
        )
    port, phase = int(sys.argv[1]), sys.argv[2]
    out_path = Path(sys.argv[3])
    if phase not in ("prime", "restore"):
        raise ValueError(f"unknown phase {phase!r}")

    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR, trust_remote_code=True)
    targets = (4096, 8192)
    prompts = {
        4096: _prompt_ids(tokenizer, 4096, seed=1729 + 4096),
        8192: _prompt_ids(tokenizer, 8192, seed=1729 + 8192),
    }
    if prompts[4096] == prompts[8192][:4096]:
        raise AssertionError("4K/8K targets must be independent deterministic prompts")
    if len(set(prompts[4096])) < 128 or len(set(prompts[8192])) < 128:
        raise AssertionError("synthetic prompt IDs lack sufficient entropy")

    session = _wait_health(port, timeout_s=900)
    metrics_before = _metrics(session, port)
    result = {
        "phase": phase,
        "port": port,
        "run_identity": {
            "model_dir": MODEL_DIR,
            "target_tokens": list(targets),
            "target_input_sha256": {str(n): _sha(ids) for n, ids in prompts.items()},
            "backend": os.environ.get("NATIVE_L3_BACKEND", "unknown"),
            "prompt_relationship": "independent deterministic token sequences with distinct seeds",
        },
        "metrics_before": _metrics_values(metrics_before),
        "targets": [],
    }

    if phase == "prime":
        for n in targets:
            item = _generate(session, port, prompts[n], tag=f"prime-{n}")
            item["target_tokens"] = n
            result["targets"].append(item)

        # Complete writes before the restart, then use the official flush API
        # to empty only L1/L2. L3 data remains in the isolated backend store.
        deadline = time.monotonic() + 300
        stable_since = None
        last_count = None
        while time.monotonic() < deadline:
            current = _metrics(session, port)
            count = _counter(current, "sglang:backuped_tokens_total")
            if count > 0 and count == last_count:
                stable_since = stable_since or time.monotonic()
                if time.monotonic() - stable_since >= 5:
                    break
            else:
                stable_since = None
            last_count = count
            time.sleep(1)
        else:
            raise TimeoutError("L3 backup counter did not settle within 300 seconds")
        result["metrics_after"] = _metrics_values(current)
        if (
            result["metrics_after"]["sglang:backuped_tokens_total"]
            <= result["metrics_before"]["sglang:backuped_tokens_total"]
        ):
            raise RuntimeError("no L3 write-through backup tokens were reported")

        flush = session.post(f"http://127.0.0.1:{port}/flush_cache?timeout=300", timeout=360)
        if flush.status_code != 200:
            raise RuntimeError(f"L1/L2 flush failed: {flush.status_code} {flush.text}")
        result["flush_cache_response"] = {
            "status": flush.status_code,
            "text": flush.text,
        }
        if "cache flushed" not in flush.text.lower():
            raise RuntimeError(f"unexpected /flush_cache response: {flush.text!r}")
        # Flush may settle write-through work initiated as the Host tier is
        # drained. Wait for the backup counter to stop moving before shutdown.
        deadline = time.monotonic() + 300
        stable_since = None
        last_count = _counter(_metrics(session, port), "sglang:backuped_tokens_total")
        while time.monotonic() < deadline:
            current = _metrics(session, port)
            count = _counter(current, "sglang:backuped_tokens_total")
            if count == last_count:
                stable_since = stable_since or time.monotonic()
                if time.monotonic() - stable_since >= 5:
                    break
            else:
                stable_since = None
            last_count = count
            time.sleep(1)
        else:
            raise TimeoutError("L3 backup counter did not settle after /flush_cache")
        result["metrics_after_flush"] = _metrics_values(current)
        if (
            result["metrics_after_flush"]["sglang:backuped_tokens_total"]
            <= result["metrics_before"]["sglang:backuped_tokens_total"]
        ):
            raise RuntimeError("/flush_cache did not leave any completed L3 write-through backups")
    else:
        # The cold process starts with fresh L1/L2 pools; keep the restore
        # workload limited to the two target prompts.
        for n in targets:
            before = _metrics(session, port)
            trigger = _generate(session, port, prompts[n], tag=f"restore-trigger-{n}")
            trigger["target_tokens"] = n
            trigger["role"] = "prefetch-trigger; TTFT is reported separately from restored replay"

            # Storage prefetch and Host-to-Device load-back are asynchronous to
            # the one-token request. Wait for the exact target prefix to finish
            # crossing both tier boundaries before measuring its cached replay.
            deadline = time.monotonic() + 180
            after = _metrics(session, port)
            while time.monotonic() < deadline:
                deltas = {
                    name: _counter(after, name) - _counter(before, name)
                    for name in METRICS
                }
                if (
                    deltas["sglang:storage_prefetch_hit_tokens_total"] >= n - 2
                    and deltas["sglang:prefetched_tokens_total"] >= n - 2
                    and deltas["sglang:load_back_tokens_total"] > 0
                ):
                    break
                time.sleep(1)
                after = _metrics(session, port)
            trigger["async_restore_wait_s"] = round(180 - (deadline - time.monotonic()), 3)
            trigger["async_restore_metrics_delta"] = {
                name: _counter(after, name) - _counter(before, name) for name in METRICS
            }
            if (
                trigger["async_restore_metrics_delta"]["sglang:storage_prefetch_hit_tokens_total"] < n - 2
                or trigger["async_restore_metrics_delta"]["sglang:prefetched_tokens_total"] < n - 2
                or trigger["async_restore_metrics_delta"]["sglang:load_back_tokens_total"] <= 0
            ):
                raise RuntimeError(
                    f"restore-{n} did not finish asynchronous L3->Host->Device transfer: {trigger}"
                )

            item = _generate(session, port, prompts[n], tag=f"restore-replay-{n}")
            item["target_tokens"] = n
            item["restore_trigger"] = trigger
            item["restore_metrics_delta"] = {
                name: _counter(after, name) - _counter(before, name) for name in METRICS
            }
            item["restore_prefetched_tokens"] = item["restore_metrics_delta"][
                "sglang:prefetched_tokens_total"
            ]
            item["restore_load_back_tokens"] = item["restore_metrics_delta"][
                "sglang:load_back_tokens_total"
            ]
            details = item.get("cached_tokens_details") or {}
            item["storage_cached_tokens"] = details.get("storage", 0)
            item["host_cached_tokens"] = details.get("host", 0)
            item["device_cached_tokens"] = details.get("device", 0)
            item["restore_storage_hit_observed"] = trigger["async_restore_metrics_delta"][
                "sglang:storage_prefetch_hit_tokens_total"
            ] >= n - 2
            item["restore_host_hit_observed"] = trigger["async_restore_metrics_delta"][
                "sglang:prefetched_tokens_total"
            ] >= n - 2
            item["restore_device_load_back_observed"] = trigger["async_restore_metrics_delta"][
                "sglang:load_back_tokens_total"
            ] > 0
            if (item.get("cached_tokens") or 0) < n - 2:
                raise RuntimeError(f"restore-{n} replay did not use the recovered prefix: {item}")
            if not item.get("output_ids"):
                raise RuntimeError(f"restore-{n} did not return greedy token IDs: {item}")
            result["targets"].append(item)

    result["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
