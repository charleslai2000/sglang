#!/usr/bin/env python3
"""L2 (Host->Device) restore check without any L3 backend.

One process, one prompt P, three observations:

1. ``prime``  — P is inserted and its KV lives on the device.
2. ``device`` — score the last 64 continuation positions while P is still
   device-resident.  This is the reference.
3. ``filler`` — unrelated prompts sized so that P *must* leave the device pool
   (nothing else is finished, so LRU demotes P to host).
4. ``restored`` — score the same 64 positions again.  No storage backend is
   configured, so a ``cached_tokens`` count of >= len(P)-1 can only be served
   from the Host pool via a Host->Device load.

Bitwise equality between ``device`` and ``restored`` is the acceptance
condition; the report also carries per-position |Δlogprob| so a partial
difference is visible instead of collapsing to a boolean.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import struct
import sys
import time

import requests

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
SERVED_CONTEXT = int(os.environ.get("T013_SERVED_CONTEXT", "32768"))
GENERATED_TOKENS = int(os.environ.get("L2_GENERATED_TOKENS", "1"))
PROBE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_reference_probe():
    path = os.path.join(PROBE_DIR, "t016_l3_probe.py")
    spec = importlib.util.spec_from_file_location("t016_l3_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tok():
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(MODEL_DIR, trust_remote_code=True)


def sha(ids):
    return hashlib.sha256(struct.pack(f"<{len(ids)}q", *ids)).hexdigest()


def exact_ids(tokenizer, n: int, seed_text: str) -> list[int]:
    """Unused fallback: tokenizing a long repeated string is pathologically slow
    with this tokenizer, so fillers use :func:`filler_ids` instead."""
    bos = tokenizer.bos_token_id
    if bos is None:
        raise RuntimeError("tokenizer has no BOS token")
    unit = tokenizer(seed_text, add_special_tokens=False)["input_ids"]
    if not unit:
        raise RuntimeError("seed text tokenized to nothing")
    body = tokenizer(
        seed_text * max(1, (n - 1 + len(unit) - 1) // len(unit)),
        add_special_tokens=False,
    )["input_ids"]
    return [bos, *body[: n - 1]]


def filler_ids(n: int, seed: int, vocab: int, bos: int) -> list[int]:
    """Deterministic filler prompt of exactly n ids without tokenizer work.

    Distinct per ``seed`` so no filler shares a prefix with the target: only
    BOS may coincide, which keeps the fillers from extending the target path.
    """
    span = max(2, vocab - 2)
    return [bos] + [
        (seed * 7_919 + (i + 1) * 104_729) % span + 1 for i in range(n - 1)
    ]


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


def main() -> None:
    port, out_path = int(sys.argv[1]), sys.argv[2]
    target = int(os.environ.get("L2_TARGET_TOKENS", "10306"))
    filler_tokens = int(os.environ.get("L2_FILLER_TOKENS", "16384"))
    filler_count = int(os.environ.get("L2_FILLER_COUNT", "2"))
    log_path = os.environ.get("T013_SERVER_LOG")

    tokenizer = _tok()
    reference = _load_reference_probe()
    ids = reference.exact_prompt_tokens(target)
    continuation_tail = tokenizer(reference.FILLER * 64, add_special_tokens=False)[
        "input_ids"
    ][:64]
    if len(continuation_tail) != 64:
        raise RuntimeError("continuation source too short")
    cont = [*ids, *continuation_tail]

    session = wait_health(port)
    passes = []

    def residency_snapshot(tag):
        """Read-only scheduler inspection; never performs a cache match/touch."""
        try:
            response = session.get(
                f"http://127.0.0.1:{port}/debug/unified-cache-residency",
                timeout=5,
            )
            if response.status_code == 200:
                return {"available": True, "data": response.json()}
        except requests.RequestException:
            pass
        return {"available": False, "reason": "no read-only residency endpoint"}

    def log_offset():
        try:
            return len(open(log_path, errors="ignore").read())
        except OSError:
            return 0

    def gen(tag, request_ids, max_new, logprob_start=None):
        if len(request_ids) + max_new > SERVED_CONTEXT:
            raise ValueError(
                f"{tag} exceeds served context: input={len(request_ids)} "
                f"output={max_new} context={SERVED_CONTEXT}"
            )
        offset = log_offset()
        body = {
            "input_ids": request_ids,
            "return_cached_tokens_details": True,
            "sampling_params": {
                "temperature": 0.0,
                "max_new_tokens": max_new,
                "ignore_eos": True,
            },
            "return_token_ids": True,
            "return_logprob": logprob_start is not None,
            "logprob_start_len": logprob_start or 0,
            "top_logprobs_num": 5 if logprob_start is not None else 0,
        }
        started = time.time()
        resp = session.post(
            f"http://127.0.0.1:{port}/generate", json=body, timeout=1800
        )
        payload = resp.json()
        if resp.status_code != 200 or payload.get("error"):
            raise RuntimeError(
                f"{tag} failed ({resp.status_code}): {str(payload)[:300]}"
            )
        meta = payload.get("meta_info", {})
        try:
            segment = open(log_path, errors="ignore").read()[offset:]
        except OSError:
            segment = ""
        counter_lines = [
            line.strip()
            for line in segment.splitlines()
            if any(
                marker in line
                for marker in (
                    "load_back_num_bytes",
                    "load_back_num_tokens",
                    "backup_num_bytes",
                    "backup_num_tokens",
                )
            )
        ]
        record = {
            "tag": tag,
            "request_tokens": len(request_ids),
            "request_sha256": sha(request_ids),
            "elapsed_s": round(time.time() - started, 3),
            "prompt_tokens": meta.get("prompt_tokens"),
            "cached_tokens": meta.get("cached_tokens"),
            "cached_tokens_details": meta.get("cached_tokens_details"),
            "transfer_counter_lines": counter_lines,
            "time_to_first_token_ms": meta.get("time_to_first_token_ms"),
            "ttft": meta.get("ttft"),
            "output_ids": payload.get("output_ids") or meta.get("output_ids"),
            "input_logprobs": meta.get("input_token_logprobs"),
            "input_top_logprobs": meta.get("input_top_logprobs"),
            "output_logprobs": meta.get("output_token_logprobs"),
            "log_counts": {
                key: segment.count(key)
                for key in (
                    "Prefill batch",
                    "Decode batch",
                    "evict",
                    "load_back",
                    "restore",
                    "Prefill batch, #new-seq: 1, #new-token: 1,",
                )
            },
        }
        passes.append(record)
        print(
            f"{tag}: prompt={record['prompt_tokens']} cached={record['cached_tokens']} "
            f"{record['elapsed_s']}s out={str(record['output_ids'])[:40]}",
            flush=True,
        )
        return record

    suffixes = [
        int(x) for x in os.environ.get("L2_SUFFIXES", "").split(",") if x.strip()
    ]

    gen("prime", ids, GENERATED_TOKENS)
    device = gen("device", cont, GENERATED_TOKENS, logprob_start=target)
    gen("device-greedy", ids, GENERATED_TOKENS)
    # Mirror the restore-side sequence exactly: the restored continuation is
    # scored after a pass that recomputes the final prompt token, so the device
    # reference must be taken after the same pass or the comparison confounds
    # demotion/restore with the recompute-insert.
    device2 = gen("device-2", cont, GENERATED_TOKENS, logprob_start=target)
    # Ascending: each pass relies on restored KV strictly older than its own
    # recomputed suffix, so a smaller-n pass must not have repaired it first.
    for n in suffixes:
        gen(f"device-suffix-{n}", cont, GENERATED_TOKENS, logprob_start=target - n)
    vocab = len(tokenizer)
    bos = tokenizer.bos_token_id or 2
    residency = [{"after": "device-reference", **residency_snapshot("before-pressure")}]
    for i in range(filler_count):
        filler = filler_ids(filler_tokens, i + 1, vocab, bos)
        gen(f"filler-{i}", filler, GENERATED_TOKENS)
        residency.append({"after": f"filler-{i}", **residency_snapshot(f"filler-{i}")})

    # Score the original target immediately after pressure. Do not issue a
    # prompt-only/generation request first: that can recompute and repopulate
    # L1, making a later cached_tokens value look like an L2 restore hit.
    restored = gen("restored", cont, GENERATED_TOKENS, logprob_start=target)
    for n in suffixes:
        # These are post-primary diagnostics; each may warm/recompute part of
        # the target and must not be used as evidence for the primary restore.
        gen(f"restored-suffix-{n}", cont, GENERATED_TOKENS, logprob_start=target - n)
    # Second consumption of the same prefix for repeatability, after recording
    # the primary no-intervening-request result.
    repeat = gen("restored-repeat", cont, GENERATED_TOKENS, logprob_start=target)
    gen("restored-greedy", ids, GENERATED_TOKENS)

    def values(rows):
        return [r for r in (rows or []) if r is not None]

    a, b = values(device["input_logprobs"]), values(restored["input_logprobs"])

    def lp(row):
        return (
            float(row[0])
            if isinstance(row, (list, tuple)) and row and row[0] is not None
            else None
        )

    pa, pb = [lp(r) for r in a], [lp(r) for r in b]
    by_tag = lambda tag: next(p for p in passes if p["tag"] == tag)
    diffs = [
        (i, x, y)
        for i, (x, y) in enumerate(zip(pa, pb))
        if x is not None and y is not None and x != y
    ]
    report = {
        "run_identity": {
            "pid": os.getpid(),
            "python": sys.executable,
            "torch_version": __import__("torch").__version__,
            "rust_backend": os.environ.get("SGLANG_UNIFIED_RADIX_TREE_CORE_BACKEND"),
            "rust_build_mode": os.environ.get("SGLANG_RUST_BUILD_MODE"),
        },
        "target_tokens": target,
        "prompt_sha256": sha(ids),
        "continuation_sha256": sha(cont),
        "filler_tokens": filler_tokens,
        "filler_count": filler_count,
        "generated_tokens_per_request": GENERATED_TOKENS,
        "expected_restore": os.environ.get("L2_REQUIRE_RESTORE", "1") == "1",
        "filler_prompts": [
            {"tag": p["tag"], "sha256": p["request_sha256"], "cached": p["cached_tokens"]}
            for p in passes
            if p["tag"].startswith("filler-")
        ],
        "passes": passes,
        "residency_snapshots": residency,
        "ttft_summary": {
            tag: {
                "elapsed_s": by_tag(tag)["elapsed_s"],
                "time_to_first_token_ms": by_tag(tag)["time_to_first_token_ms"],
                "ttft": by_tag(tag)["ttft"],
            }
            for tag in ("device", "restored")
        },
        "correctness": {
            "device_scored_positions": len(a),
            "restored_scored_positions": len(b),
            "device_cached": device["cached_tokens"],
            "device_cache_details": device.get("cached_tokens_details"),
            "restored_cached": restored["cached_tokens"],
            "restored_cache_details": restored.get("cached_tokens_details"),
            "device_full_hit": device["cached_tokens"] == len(ids),
            "restored_full_hit": (restored["cached_tokens"] or 0) >= len(ids) - 1,
            "logprobs_equal": a == b and len(a) >= 50 and len(a) == len(b),
            "top5_equal": device["input_top_logprobs"] == restored["input_top_logprobs"]
            and len(device["input_top_logprobs"] or []) >= 50,
            "greedy_ids_equal": next(p for p in passes if p["tag"] == "device-greedy")[
                "output_ids"
            ]
            == next(p for p in passes if p["tag"] == "restored-greedy")["output_ids"],
            "differing_positions": len(diffs),
            "max_abs_diff": max((abs(x - y) for _, x, y in diffs), default=0.0),
            "per_position_abs_diff": [
                None if (x is None or y is None) else round(abs(x - y), 9)
                for x, y in zip(pa, pb)
            ],
        },
    }
    def compare_tail(dev_tag, res_tag, n=64):
        dd = [lp(r) for r in values(by_tag(dev_tag)["input_logprobs"])[-n:]]
        rr = [lp(r) for r in values(by_tag(res_tag)["input_logprobs"])[-n:]]
        diffs = [
            (i, x, y)
            for i, (x, y) in enumerate(zip(dd, rr))
            if x is not None and y is not None and x != y
        ]
        return {
            "device_cached": by_tag(dev_tag)["cached_tokens"],
            "restored_cached": by_tag(res_tag)["cached_tokens"],
            "scored": len(dd),
            "differing": len(diffs),
            "max_abs_diff": max((abs(x - y) for _, x, y in diffs), default=0.0),
            "equal": bool(dd) and dd == rr,
        }

    d2 = [lp(r) for r in values(device2["input_logprobs"])]
    d1v = [lp(r) for r in values(device["input_logprobs"])]
    report["device_after_recompute"] = {
        "equal_to_device": d2 == d1v,
        "differing": sum(1 for x, y in zip(d1v, d2) if x is not None and y is not None and x != y),
        "max_abs_diff": max(
            (abs(x - y) for x, y in zip(d1v, d2) if x is not None and y is not None),
            default=0.0,
        ),
        "cached": device2["cached_tokens"],
    }
    report["repeat_restore"] = {
        "equal_to_device": [lp(r) for r in values(repeat["input_logprobs"])]
        == [lp(r) for r in values(device["input_logprobs"])],
        "identical_to_first_restore": repeat["input_logprobs"]
        == restored["input_logprobs"],
        "cached": repeat["cached_tokens"],
    }
    report["suffix_bisect"] = {
        str(n): compare_tail(f"device-suffix-{n}", f"restored-suffix-{n}")
        for n in suffixes
    }
    c = report["correctness"]
    expected_restore = report["expected_restore"]
    c["pass"] = c["device_full_hit"] and c["greedy_ids_equal"] and (
        c["restored_full_hit"]
        and c["logprobs_equal"]
        and c["top5_equal"]
        if expected_restore
        else not c["restored_full_hit"]
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as handle:
        json.dump(report, handle, indent=2)
    print(
        json.dumps(
            {k: v for k, v in c.items() if k != "per_position_abs_diff"}, indent=2
        )
    )
    if not c["pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
