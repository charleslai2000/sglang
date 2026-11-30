#!/usr/bin/env python3
"""Map the node key ranges recorded by SGLANG_DIAG_DUMP_PAGES onto positions.

The diagnostic appends one JSON line per node in each load/backup ACK with the
node's ``keys_n``, ``first_key`` and ``last_key`` (chained anchor hashes). This
script rebuilds the prompt's own hash chain and reports which prompt positions
each node covers, so a restore that stops short of the final prompt position is
visible as a coverage gap rather than inferred from byte counts.

Read-only.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from array import array


def _load_prompt(target: int):
    here = os.path.dirname(os.path.abspath(__file__))
    probe_path = os.path.join(os.path.dirname(here), "t016_l3_probe.py")
    spec = importlib.util.spec_from_file_location("probe", probe_path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe.exact_prompt_tokens(target)


def hash_positions(ids):
    from sglang.srt.mem_cache.utils import compute_node_hash_values

    class _Node:
        def __init__(self, key, parent=None, hashes=None):
            self.key = key
            self.parent = parent
            self.hash_value = hashes

    hashes = compute_node_hash_values(
        _Node(array("q", list(ids)), _Node(array("q"), hashes=[])), 1
    )
    return {str(h): i for i, h in enumerate(hashes)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", required=True)
    ap.add_argument("--target", type=int, default=10306)
    ap.add_argument("--stage", default="load")
    ap.add_argument("--out")
    args = ap.parse_args()

    path = os.path.join(args.dump, f"{args.stage}-coverage.jsonl")
    if not os.path.exists(path):
        raise SystemExit(f"missing {path}")
    rows = [json.loads(line) for line in open(path) if line.strip()]
    if not rows:
        raise SystemExit(f"no rows in {path}")

    pos = hash_positions(_load_prompt(args.target))
    report = {"stage": args.stage, "rows": len(rows), "nodes": [], "covered": []}
    covered = set()
    for row in rows:
        first = pos.get(row.get("first_key", ""))
        last = pos.get(row.get("last_key", ""))
        span = None
        if first is not None and last is not None and last >= first:
            span = [first, last]
            covered.update(range(first, last + 1))
        report["nodes"].append(
            {
                "node": row["node"],
                "keys_n": row.get("keys_n"),
                "span": span,
                "kv_n": row.get("kv_n"),
                "kv_host_n": row.get("kv_host_n"),
                "swa_n": row.get("swa_n"),
                "swa_host_n": row.get("swa_host_n"),
                "kv_has_host": row.get("kv_has_host"),
                "swa_has_host": row.get("swa_has_host"),
            }
        )
        print(
            f"node={row['node']:6d} keys={row.get('keys_n'):5d} span={span} "
            f"kv_n={row.get('kv_n')} kv_host_n={row.get('kv_host_n')} "
            f"swa_n={row.get('swa_n')} swa_host_n={row.get('swa_host_n')}"
        )

    covered = sorted(covered)
    gaps = []
    if covered:
        prev = None
        for p in covered:
            if prev is not None and p != prev + 1:
                gaps.append([prev + 1, p - 1])
            prev = p
    report["covered_range"] = [covered[0], covered[-1]] if covered else None
    report["covered_tokens"] = len(covered)
    report["gaps"] = gaps
    report["final_position_covered"] = (args.target - 1) in set(covered)
    print(
        f"\ncovered_tokens={len(covered)} range={report['covered_range']} "
        f"gaps={gaps} final_position_covered={report['final_position_covered']}"
    )
    if args.out:
        with open(args.out, "w") as handle:
            json.dump(report, handle, indent=2)
        print(f"wrote {args.out}")
    if not report["final_position_covered"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
