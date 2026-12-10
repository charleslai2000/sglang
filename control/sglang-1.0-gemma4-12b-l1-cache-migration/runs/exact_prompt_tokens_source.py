#!/usr/bin/env python3
"""Same-process L3 round trip: repeat one long prompt with pools too small to hold it.

With a device pool and a host pool both smaller than the request, the second
request can only be served from the durable extent tier. Prints cached tokens
per pass and the storage dispositions found in the server log.
"""

from __future__ import annotations

import hashlib
import logging
import json
import os
import struct
import sys
import time

import requests

logging.getLogger("transformers").setLevel(logging.ERROR)

FILLER = (
    "The cache hierarchy keeps a token sequence on the device, then in host DRAM, "
    "then in the durable extent tier. Restoring it must reproduce the same logits. "
)


def exact_prompt_tokens(target_tokens: int) -> list[int]:
    """Build one deterministic filler prompt with exactly target_tokens IDs.

    Keep the leading BOS that the GGUF server restores at startup; omitting it
    creates a different chained-hash namespace and cannot exercise the primed
    extent keys.
    """
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(
        "/data/sglang-hicache/gemma4-12b/model", trust_remote_code=True
    )
    if target_tokens < 1:
        raise ValueError("target_tokens must be positive")
    bos = tokenizer.bos_token_id
    if bos is None:
        raise RuntimeError("Gemma4 tokenizer has no BOS token")
    unit_tokens = len(tokenizer(FILLER, add_special_tokens=False)["input_ids"])
    if unit_tokens == 0:
        raise RuntimeError("filler tokenized to an empty sequence")
    repeats = max(1, (target_tokens - 1 + unit_tokens - 1) // unit_tokens)
    body = tokenizer(
        FILLER * repeats, add_special_tokens=False
    )["input_ids"]
    while len(body) < target_tokens - 1:
        missing = target_tokens - 1 - len(body)
        repeats += max(1, (missing + unit_tokens - 1) // unit_tokens)
        body = tokenizer(
            FILLER * repeats, add_special_tokens=False
        )["input_ids"]
    ids = [bos, *body[: max(0, target_tokens - 1)]]
    if len(ids) < target_tokens:
        raise RuntimeError(
            f"prompt source too short: requested {target_tokens}, produced {len(ids)}"
        )
    return ids


def wait_health(port: int, timeout: int = 900) -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    deadline = time.time() + timeout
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


def run_genuine_miss_probe(session, port: int, ids: list[int]):
    log_path = os.environ.get("T013_SERVER_LOG")
    prior_log = open(log_path, errors="ignore").read() if log_path else ""
    miss_ids = list(ids)
    miss_index = int(os.environ.get("T013_MISS_INDEX", "2"))
    if miss_index <= 0 or miss_index >= len(miss_ids):
        raise ValueError(f"invalid miss index {miss_index} for {len(miss_ids)} ids")
    miss_ids[miss_index] = (miss_ids[miss_index] + 1) % 262144
    seed_probe = None
    if os.environ.get("T013_SEED_UNKNOWN_HASH") == "1":
        seed_len = min(int(os.environ.get("T013_MISS_ANCHOR_TOKENS", "64")), len(ids) - 1)
        if seed_len <= miss_index:
            raise ValueError("miss anchor must extend beyond the changed token")
        seed_ids = list(ids[:seed_len])
        seed_ids[miss_index] = miss_ids[miss_index]
        seed = session.post(
            f"http://127.0.0.1:{port}/generate",
            json={
                "input_ids": seed_ids,
                "sampling_params": {"temperature": 0.0, "max_new_tokens": 1},
            },
            timeout=600,
        )
        seed_payload = seed.json()
        if seed.status_code != 200 or seed_payload.get("error"):
            raise RuntimeError(f"unknown-hash seed request failed: {seed.text[:300]}")
        seed_probe = {
            "status": seed.status_code,
            "prompt_tokens": seed_payload.get("meta_info", {}).get("prompt_tokens"),
            "cached_tokens": seed_payload.get("meta_info", {}).get("cached_tokens"),
            "anchor_tokens": seed_len,
            "request_ids_sha256": hashlib.sha256(
                struct.pack(f"<{len(seed_ids)}q", *seed_ids)
            ).hexdigest(),
        }
        prior_log = open(log_path, errors="ignore").read() if log_path else ""
    observed_log_offset = len(prior_log)
    miss = session.post(
        f"http://127.0.0.1:{port}/generate",
        json={
            "input_ids": miss_ids,
            "sampling_params": {"temperature": 0.0, "max_new_tokens": 1},
        },
        timeout=1800,
    )
    miss_payload = miss.json()
    miss_meta = miss_payload.get("meta_info", {})
    current_log = open(log_path, errors="ignore").read() if log_path else ""
    miss_log = current_log[len(prior_log) :]
    miss_probe = {
        "status": miss.status_code,
        "probe_order": "before_exact_restore",
        "changed_token_index": miss_index,
        "unknown_anchor_tokens": seed_probe.get("anchor_tokens") if seed_probe else None,
        "seed_status": seed_probe.get("status") if seed_probe else None,
        "seed_prompt_tokens": seed_probe.get("prompt_tokens") if seed_probe else None,
        "seed_cached_tokens": seed_probe.get("cached_tokens") if seed_probe else None,
        "seed_request_ids_sha256": seed_probe.get("request_ids_sha256") if seed_probe else None,
        "prompt_tokens": miss_meta.get("prompt_tokens"),
        "cached_tokens": miss_meta.get("cached_tokens"),
        "request_ids_sha256": hashlib.sha256(
            struct.pack(f"<{len(miss_ids)}q", *miss_ids)
        ).hexdigest(),
        "error": miss_payload.get("error"),
        "prefetch_issued": miss_log.count("evt=prefetch_issued"),
        "prefetch_revoked": miss_log.count("evt=prefetch_revoke"),
        "storage_miss": miss_log.count("storage_hit=0"),
        "restore_recompute": miss_log.count("restore_recompute"),
    }
    if miss.status_code != 200 or miss_payload.get("error"):
        raise RuntimeError(f"genuine-miss request failed: {miss_payload.get('error')}")
    return miss_probe, observed_log_offset


def main() -> None:
    port, out_path = int(sys.argv[1]), sys.argv[2]
    target = int(os.environ.get("T013_TARGET_TOKENS", "20000"))
    ids = exact_prompt_tokens(target)
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(
        "/data/sglang-hicache/gemma4-12b/model", trust_remote_code=True
    )
    # Keep scored suffix logits small enough for the frozen 24 GiB GPU budget:
    # one token row is a full-vocabulary vector, even with top-5 requested.
    continuation_tail = tokenizer(
        FILLER * 64, add_special_tokens=False
    )["input_ids"][:64]
    if len(continuation_tail) != 64:
        raise RuntimeError(
            f"continuation source too short: produced {len(continuation_tail)} tokens"
        )
    continuation_ids = [*ids, *continuation_tail]
    session = wait_health(port)
    miss_probe = None
    probes = []
    passes = []
    observed_log_offset = 0
    if os.environ.get("T013_MISS_PROBE") == "1" and len(ids) > 2:
        miss_probe, observed_log_offset = run_genuine_miss_probe(session, port, ids)
    if os.environ.get("T013_PROBE_PHASE") == "restore":
        # Ensure this is one restored, useful anchor, not the two-token startup
        # anchor created by /health_generate. The runner fail-closes unless the
        # exact prompt remains queryable from L3 after this request.
        # T013_PRIME_MAX_PASSES=1 runs a single pass: the warm repeats re-match
        # the prompt one token short of its end, which splits the final prefill
        # node while its L3 write may still be pending.
        for attempt in range(int(os.environ.get("T013_PRIME_MAX_PASSES", "12"))):
            resp = session.post(
                f"http://127.0.0.1:{port}/generate",
                json={
                    "input_ids": ids,
                    "sampling_params": {
                        "temperature": 0.0,
                        "max_new_tokens": 8,
                        "ignore_eos": True,
                    },
                    "return_token_ids": True,
                },
                timeout=1800,
            )
            payload = resp.json()
            if resp.status_code != 200 or payload.get("error"):
                raise RuntimeError(f"prime pass {attempt} failed: {payload.get('error')}")
            meta = payload.get("meta_info", {})
            probes.append((f"prefix-{attempt}", ids, 8, 0, payload))
            cached = int(meta.get("cached_tokens") or 0)
            if cached >= target - 2:
                break
            time.sleep(2)
        else:
            raise RuntimeError("could not warm exact prefix to a full L1 hit before L3 miss test")
    if not probes:
        # Prime arm: request count is a control variable.  3 passes (default)
        # re-match the prompt one token short of its end, which splits the final
        # prefill node; 1 pass leaves that node intact so a persisted-page
        # defect can be attributed to the split path.
        prime_passes = max(1, int(os.environ.get("T013_PRIME_PASSES", "3")))
        probes = [
            (f"prefix-{index}", ids, 8, 0, None) for index in range(prime_passes)
        ]
    # Score a fresh 64-token continuation from the cached prefix on both
    # arms. This compares actual served logits after L1-warm vs L3-restored KV,
    # instead of relying on generation parity alone.
    probes.append(("continuation", continuation_ids, 1, target, None))
    if os.environ.get("T013_TAIL_PROBE") == "1":
        # Score the last 64 PROMPT positions from the cached prefix.  A restore
        # divergence then shows where it starts (a Full chunk boundary versus
        # the final sliding window) instead of only one token later.
        tail_len = min(64, target - 2)
        probes.append(("prefix-tail", ids, 1, target - tail_len, None))
    for index, (label, request_ids, max_new_tokens, logprob_start, cached_payload) in enumerate(probes):
        request_logprobs = label in ("continuation", "prefix-tail")
        resp = (
            None
            if cached_payload is not None
            else session.post(
                f"http://127.0.0.1:{port}/generate",
                json={
                "input_ids": request_ids,
                "sampling_params": {
                    "temperature": 0.0,
                    "max_new_tokens": max_new_tokens,
                    "ignore_eos": True,
                },
                "return_token_ids": True,
                # Full-prefix scoring can allocate a vocab-sized temporary;
                # only score the bounded continuation after the cached prefix.
                "return_logprob": request_logprobs,
                "logprob_start_len": logprob_start if request_logprobs else 0,
                "top_logprobs_num": 5 if request_logprobs else 0,
                },
                timeout=1800,
            )
        )
        payload = cached_payload if cached_payload is not None else resp.json()
        meta = payload.get("meta_info", {})
        if (resp is not None and resp.status_code != 200) or payload.get("error"):
            status = None if resp is None else resp.status_code
            body = payload.get("error") or ("cached response" if resp is None else resp.text[:300])
            raise RuntimeError(f"request pass {index} failed ({status}): {body}")
        passes.append(
            {
                "pass": index,
                "label": label,
                "request_ids_sha256": hashlib.sha256(
                    struct.pack(f"<{len(request_ids)}q", *request_ids)
                ).hexdigest(),
                "prompt_tokens": meta.get("prompt_tokens"),
                "cached_tokens": meta.get("cached_tokens"),
                "input_ids_sha256": hashlib.sha256(
                    struct.pack(f"<{len(request_ids)}q", *request_ids)
                ).hexdigest(),
                "output_ids": payload.get("output_ids") or meta.get("output_ids"),
                "output_text": payload.get("text"),
                "input_logprobs": meta.get("input_token_logprobs"),
                "input_top_logprobs": meta.get("input_top_logprobs"),
                "output_logprobs": meta.get("output_token_logprobs"),
                "output_top_logprobs": meta.get("output_top_logprobs"),
                "logprob_start_len": logprob_start,
            }
        )
        print(passes[-1], flush=True)
        time.sleep(5)
    log_path = os.environ.get("T013_SERVER_LOG")
    log = open(log_path, errors="ignore").read() if log_path else ""
    probe_log = log[observed_log_offset:] if observed_log_offset else log
    payload = {
        "target_tokens": target,
        "request_tokens": len(ids),
        "continuation_tokens": len(continuation_ids),
        "continuation_ids_sha256": hashlib.sha256(
            struct.pack(f"<{len(continuation_ids)}q", *continuation_ids)
        ).hexdigest(),
        "prompt_ids_sha256": hashlib.sha256(
            struct.pack(f"<{len(ids)}q", *ids)
        ).hexdigest(),
        "passes": passes,
        "genuine_miss_probe": miss_probe,
        "miss_probe_order_ok": miss_probe is None or miss_probe.get("probe_order") == "before_exact_restore",
        "log": {
            "storage_hit_1": probe_log.count("storage_hit=1"),
            "extent_read": probe_log.count("evt=extent_read"),
            "restore_disposition": probe_log.count("disposition=RESTORE"),
            "restore_recompute": probe_log.count("restore_recompute"),
            "prefetch_issued": probe_log.count("evt=prefetch_issued"),
            "prefetch_revoked": probe_log.count("evt=prefetch_revoke"),
            "storage_miss": probe_log.count("storage_hit=0"),
        },
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as handle:
        json.dump(payload, handle, indent=1)
    print(json.dumps(payload["log"]))


if __name__ == "__main__":
    main()
