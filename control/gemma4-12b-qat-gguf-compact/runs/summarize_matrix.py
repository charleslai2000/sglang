#!/usr/bin/env python3
"""Collect the 12B performance matrix cells into one Markdown table."""

from __future__ import annotations

import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CELLS = os.path.join(ROOT, "runs", "cells")


def cell_summary(path: str) -> dict:
    with open(os.path.join(path, "official-summary.json")) as handle:
        summary = json.load(handle)
    pools = {}
    pool_file = os.path.join(path, "pools.txt")
    if not os.path.exists(pool_file):
        pool_file = os.path.join(path, "capacity-at-start.metrics")
    if os.path.exists(os.path.join(path, "model-info.json")):
        with open(os.path.join(path, "model-info.json")) as handle:
            info = json.load(handle)
        pools["max_total_num_tokens"] = info.get("max_total_num_tokens")
        pools["max_running_requests"] = info.get("max_running_requests")
    summary.update(pools)
    summary["dir"] = os.path.basename(path)
    return summary


def main() -> None:
    tag = sys.argv[1] if len(sys.argv) > 1 else "r1"
    rows = []
    for path in sorted(glob.glob(os.path.join(CELLS, f"*-{tag}"))):
        if not os.path.exists(os.path.join(path, "official-summary.json")):
            continue
        rows.append(cell_summary(path))
    header = (
        "| cell | req | failed | TPS | TTFT s | TPOT ms | latency s | "
        "in tok/s | cache hit |\n|---|---|---|---|---|---|---|---|---|\n"
    )
    body = ""
    for row in rows:
        body += (
            f"| {row['dir']} | {row['completed_requests']}/{row['total_requests']} | "
            f"{row['failed_requests']} | {row['official_output_token_throughput']:.2f} | "
            f"{row['average_ttft_s']:.2f} | {row['average_itl_s'] * 1e3:.1f} | "
            f"{row['average_latency_s']:.2f} | "
            f"{row['official_input_token_throughput']:.0f} | "
            f"{row['cache_hit_rate']:.3f} |\n"
        )
    print(header + body)
    with open(os.path.join(ROOT, "runs", f"matrix-{tag}.md"), "w") as handle:
        handle.write(header + body)


if __name__ == "__main__":
    main()
