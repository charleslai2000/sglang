#!/usr/bin/env python3
"""T019.2 item 5: tier counters for the six paired cells.

Complements ``analyze_tier_cells.py`` with the per-tier work counters the
service exports, so the throughput differences can be attributed: L1 hits,
D->H backups, H->D loads, L3 extent reads/writes, and forward device time.

Counters are taken as a delta between metrics-at-start.prom and
metrics-at-end.prom. Fails closed on a missing cell or a missing counter.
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
COUNTERS = [
    "sglang:cached_tokens_total",
    "sglang:prefetched_tokens_total",
    "sglang:load_back_tokens_total",
    "sglang:backuped_tokens_total",
    "sglang:hicache_backup_tokens_total",
    "sglang:hicache_backup_bytes_total",
    "sglang:evicted_tokens_total",
    "sglang:forward_execution_seconds_total",
]
# Counters every host-enabled tier must export; the storage-only ones
# (prefetched/backuped) exist only where a storage backend is attached.
REQUIRED_ENABLED = {
    "sglang:cached_tokens_total",
    "sglang:load_back_tokens_total",
    "sglang:hicache_backup_tokens_total",
    "sglang:evicted_tokens_total",
    "sglang:forward_execution_seconds_total",
}


def parse_prom(path: pathlib.Path) -> dict:
    """Sum every sample of each counter across label sets."""
    totals: dict[str, float] = {}
    if not path.exists():
        return totals
    for line in path.read_text().splitlines():
        if line.startswith("#") or not line.strip():
            continue
        name, _, rest = line.partition("{")
        if not rest:
            name, _, value = line.partition(" ")
        else:
            value = line.rsplit(" ", 1)[-1]
        try:
            number = float(value)
        except ValueError:
            continue
        totals[name] = totals.get(name, 0.0) + number
    return totals


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--runs", default=str(pathlib.Path(__file__).resolve().parents[1])
    )
    args = parser.parse_args()
    runs = pathlib.Path(args.runs)

    rows = []
    for workload, tier, name in CELLS:
        cell = runs / "cells" / name
        summary = cell / "official-summary.json"
        if not summary.exists():
            print(f"ERROR {name}: missing official-summary.json")
            return 1
        start = parse_prom(cell / "metrics-at-start.prom")
        end = parse_prom(cell / "metrics-at-end.prom")
        rec = {"workload": workload, "tier": tier, "cell": name}
        rec.update(json.loads(summary.read_text()))
        for counter in COUNTERS:
            if counter not in end:
                # The hierarchical-cache counters do not exist without a
                # host tier, so only an enabled tier missing one is an error.
                if tier != "l1" and counter in REQUIRED_ENABLED:
                    print(f"ERROR {name}: missing counter {counter}")
                    return 1
                rec[counter] = None
                continue
            rec[counter] = end[counter] - start.get(counter, 0.0)
        log = cell / "server.log"
        text = log.read_text(errors="ignore") if log.exists() else ""
        rec["extent_write"] = len(re.findall(r"\bextent_write\b", text))
        rec["extent_read"] = len(re.findall(r"\bextent_read\b", text))
        rows.append(rec)

    head = (
        f"{'workload':8s} {'tier':4s} {'duty%':>6s} {'fwd_s':>8s} {'tps':>6s} "
        f"{'L1_hit':>9s} {'L2_pref':>9s} {'L2_load':>9s} {'D2H_tok':>9s} {'D2H_GB':>7s} "
        f"{'evict_tok':>10s} {'l3_w':>6s} {'l3_r':>5s}"
    )
    print(head)
    def fmt(value, width=9, digits=0, scale=1.0):
        if value is None:
            return "-".rjust(width)
        return f"{value / scale:{width}.{digits}f}"

    for r in rows:
        print(
            f"{r['workload']:8s} {r['tier']:4s} {r['forward_duty_pct_vs_bench_window']:6.2f} "
            f"{r['sglang:forward_execution_seconds_total']:8.1f} "
            f"{r['official_output_token_throughput']:6.2f} "
            f"{fmt(r['sglang:cached_tokens_total'])} {fmt(r['sglang:prefetched_tokens_total'])} "
            f"{fmt(r['sglang:load_back_tokens_total'])} {fmt(r['sglang:hicache_backup_tokens_total'])} "
            f"{fmt(r['sglang:hicache_backup_bytes_total'], 7, 2, 1e9)} "
            f"{fmt(r['sglang:evicted_tokens_total'], 10)} "
            f"{r['extent_write']:6d} {r['extent_read']:5d}"
        )

    print()
    for workload in ("c8", "long"):
        group = [r for r in rows if r["workload"] == workload]
        base = group[0]
        for r in group[1:]:
            d_tps = 100 * (
                r["official_output_token_throughput"]
                / base["official_output_token_throughput"]
                - 1
            )
            d_fwd = (
                r["sglang:forward_execution_seconds_total"]
                - base["sglang:forward_execution_seconds_total"]
            )
            d_bench = r["bench_duration_seconds"] - base["bench_duration_seconds"]
            print(
                f"{workload} {r['tier']}: TPS {d_tps:+.1f}%  forward {d_fwd:+.1f}s  "
                f"bench {d_bench:+.1f}s  (non-forward {d_bench - d_fwd:+.1f}s)"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
