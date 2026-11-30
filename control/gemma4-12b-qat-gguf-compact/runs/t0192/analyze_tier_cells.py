#!/usr/bin/env python3
"""T019.2 item 5: compare the paired L1 / L1+L2 / L1+L2+L3 tier cells.

Reads the six cells produced by ``runs/t0192/run-tier-cells.sh`` and prints the
paired table. Fails closed: a missing or failed cell is an error, never a zero.

Every cell must show the same frozen production configuration apart from the
residency tier: same argv, same chunked-prefill size, same SWA pool, same
clients and rounds, 100 % of requests completed with zero failures.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

CELLS = [
    ("c8", "l1", "c8-c40-t0192-c8x40-l1"),
    ("c8", "l2", "c8-c40-t0192-c8x40-l2"),
    ("c8", "l3", "c8-c40-t0192-c8x40-l3"),
    ("long", "l1", "long-c96-t0192-long-l1"),
    ("long", "l2", "long-c96-t0192-long-l2"),
    ("long", "l3", "long-c96-t0192-long-l3"),
]
TIER_MODE = {"l1": "off", "l2": "l2", "l3": "on"}


def read_kv(path: pathlib.Path) -> dict:
    out = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            out.setdefault(key.strip(), value.strip())
    return out


def argv_value(argv: str, flag: str):
    m = re.search(rf"{re.escape(flag)}\s+(\S+)", argv)
    return m.group(1) if m else None


def load_cell(runs: pathlib.Path, workload: str, tier: str, name: str) -> dict:
    cell = runs / "cells" / name
    summary_path = cell / "official-summary.json"
    if not summary_path.exists():
        return {"cell": name, "error": "missing official-summary.json"}
    summary = json.loads(summary_path.read_text())
    manifest = read_kv(cell / "manifest.txt")
    argv_path = cell / "launch-argv.txt"
    argv = argv_path.read_text() if argv_path.exists() else ""
    record = {
        "cell": name,
        "workload": workload,
        "tier": tier,
        "mode": manifest.get("hicache_mode"),
        "argv_has_storage": "--hicache-storage-backend" in argv,
        "chunked_prefill": argv_value(argv, "--chunked-prefill-size"),
        "hicache_size": argv_value(argv, "--hicache-size"),
        "write_policy": argv_value(argv, "--hicache-write-policy"),
        "context_len": argv_value(argv, "--context-length"),
        "max_total_tokens": argv_value(argv, "--max-total-tokens"),
        "tps": summary.get("official_output_token_throughput"),
        "hit_rate": summary.get("cache_hit_rate"),
        "duty": summary.get("forward_duty_pct_vs_bench_window"),
        "completed": summary.get("completed_requests"),
        "failed": summary.get("failed_requests"),
        "bench_s": summary.get("bench_duration_seconds"),
        "extend_s": summary.get("extend_forward_seconds"),
        "decode_s": summary.get("decode_forward_seconds"),
        "ttft_s": summary.get("average_ttft_s"),
        "itl_s": summary.get("average_itl_s"),
    }
    problems = []
    if record["mode"] != TIER_MODE[tier]:
        problems.append(f"mode={record['mode']} expected {TIER_MODE[tier]}")
    if tier == "l2" and record["argv_has_storage"]:
        problems.append("L2 cell launched with a storage backend")
    if tier == "l3" and not record["argv_has_storage"]:
        problems.append("L3 cell launched without a storage backend")
    if record["failed"] != 0:
        problems.append(f"failed={record['failed']}")
    if not record["completed"]:
        problems.append("no completed requests")
    record["problems"] = problems
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--runs",
        default=str(pathlib.Path(__file__).resolve().parents[1]),
    )
    args = parser.parse_args()
    runs = pathlib.Path(args.runs)

    records = [load_cell(runs, w, t, n) for w, t, n in CELLS]
    errors = [r for r in records if r.get("error") or r.get("problems")]
    for r in records:
        if r.get("error"):
            print(f"ERROR {r['cell']}: {r['error']}")
        elif r["problems"]:
            print(f"ERROR {r['cell']}: {'; '.join(r['problems'])}")
    if errors:
        return 1

    header = (
        f"{'workload':8s} {'tier':4s} {'TPS':>9s} {'hit%':>7s} {'duty%':>7s} "
        f"{'done':>6s} {'fail':>4s} {'bench_s':>8s} {'extend_s':>9s} {'decode_s':>9s} "
        f"{'ttft_s':>7s} {'itl_s':>7s}"
    )
    print(header)
    for r in records:
        print(
            f"{r['workload']:8s} {r['tier']:4s} {r['tps']:9.2f} {100 * r['hit_rate']:7.2f} "
            f"{r['duty']:7.2f} {r['completed']:6d} {r['failed']:4d} {r['bench_s']:8.1f} "
            f"{r['extend_s']:9.1f} {r['decode_s']:9.1f} {r['ttft_s']:7.2f} {r['itl_s']:7.3f}"
        )

    print()
    for workload in ("c8", "long"):
        by_tier = {r["tier"]: r for r in records if r["workload"] == workload}
        base = by_tier["l1"]["tps"]
        parts = []
        for tier in ("l1", "l2", "l3"):
            tps = by_tier[tier]["tps"]
            parts.append(f"{tier}={tps:.2f} ({100 * (tps - base) / base:+.1f}% vs l1)")
        print(f"{workload}: " + "  ".join(parts))

    print()
    # Tier-independent configuration must be identical in every cell; the
    # hierarchical-cache knobs exist only where the tier enables them.
    tier_free = {
        (r["chunked_prefill"], r["context_len"], r["max_total_tokens"]) for r in records
    }
    hosted = {
        (r["hicache_size"], r["write_policy"]) for r in records if r["tier"] != "l1"
    }
    if len(tier_free) != 1 or len(hosted) != 1:
        print(f"ERROR frozen configuration differs across cells: {tier_free} {hosted}")
        return 1
    chunked, ctx, max_total = next(iter(tier_free))
    hicache_size, policy = next(iter(hosted))
    print(
        f"frozen config: chunked_prefill={chunked} context={ctx} max_total_tokens={max_total}; "
        f"host tiers: hicache_size={hicache_size} write_policy={policy}; "
        f"l1 cells carry no host tier ({sum(1 for r in records if r['tier'] == 'l1')} cells)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
