#!/usr/bin/env python3
"""Attribute service CUDA kernels to NVTX forward ranges via Runtime correlationId.

Usage:
  python analyze_nsys_correlation.py nsys.sqlite --l3-rid t001-4096-r1-l3-B-target

Only CUDA Runtime calls whose globalTid belongs to the NVTX service process are
considered. A launch is attributed only when its Runtime correlationId has a
matching CUDA kernel activity row and the kernel interval intersects the
specified NVTX forward range. Unmatched runtime launches and kernels are
reported, not silently discarded. All times are Nsight nanoseconds.
"""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict


def pid_from_global_tid(global_tid):
    return int(global_tid) >> 32


def intersect(a0, a1, b0, b1):
    return max(0, min(a1, b1) - max(a0, b0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sqlite")
    ap.add_argument("--l3-rid", required=True)
    ap.add_argument("--a-rid", required=True)
    args = ap.parse_args()
    db = sqlite3.connect(args.sqlite)
    db.row_factory = sqlite3.Row
    nvtx = db.execute(
        "SELECT start,end,text,globalTid FROM NVTX_EVENTS "
        "WHERE text LIKE 'sglang.forward %' OR text LIKE 'sglang.l3_read %'"
    ).fetchall()
    l3 = [
        r
        for r in nvtx
        if r["text"].startswith("sglang.l3_read ") and args.l3_rid in r["text"]
    ]
    if len(l3) != 1:
        raise SystemExit(
            f"expected exactly one L3 range for {args.l3_rid}, got {len(l3)}"
        )
    l3 = l3[0]
    forwards = [r for r in nvtx if r["text"].startswith("sglang.forward ")]
    a_forwards = [
        r
        for r in forwards
        if args.a_rid in r["text"] and "forward_mode=DECODE" in r["text"]
    ]
    tids = {int(r["globalTid"]) for r in a_forwards}
    tids.add(int(l3["globalTid"]))
    placeholders = ",".join("?" for _ in tids)
    runtimes = db.execute(
        f"SELECT start,end,globalTid,correlationId,nameId,returnValue "
        f"FROM CUPTI_ACTIVITY_KIND_RUNTIME WHERE globalTid IN ({placeholders})",
        tuple(tids),
    ).fetchall()
    pids = {int(tid) & ~0xFFFFFF for tid in tids}
    pph = ",".join("?" for _ in pids)
    kernels = db.execute(
        f"SELECT start,end,globalPid,streamId,correlationId,shortName,demangledName,graphNodeId "
        f"FROM CUPTI_ACTIVITY_KIND_KERNEL WHERE globalPid IN ({pph})",
        tuple(pids),
    ).fetchall()
    kernels_by_corr = defaultdict(list)
    for k in kernels:
        kernels_by_corr[int(k["correlationId"])].append(k)
    l3_start, l3_end = int(l3["start"]), int(l3["end"])
    overlapping_forwards = [
        f for f in a_forwards
        if intersect(int(f["start"]), int(f["end"]), l3_start, l3_end)
    ]
    runtime_by_tid = defaultdict(list)
    for r in runtimes:
        runtime_by_tid[int(r["globalTid"])].append(r)

    # Strict Runtime correlationId joins are meaningful for ordinary launches.
    # CUDA Graph node activity can use node correlation IDs rather than the host
    # graph-launch ID; preserve those rows separately as temporal containment.
    strict_rows = []
    unmatched_runtime = []
    contained_kernel_rows = []
    for f in overlapping_forwards:
        f0, f1 = int(f["start"]), int(f["end"])
        fruntime = [
            r for r in runtime_by_tid[int(f["globalTid"])]
            if f0 <= int(r["start"]) and int(r["end"]) <= f1
        ]
        for r in fruntime:
            corr = int(r["correlationId"])
            matches = kernels_by_corr.get(corr, [])
            if not matches:
                unmatched_runtime.append({
                    "forward": f["text"], "correlationId": corr,
                    "runtime_start_ns": int(r["start"]), "runtime_end_ns": int(r["end"]),
                })
            for k in matches:
                ov = intersect(f0, f1, int(k["start"]), int(k["end"]))
                if ov:
                    strict_rows.append((int(k["start"]), int(k["end"]), corr, k["shortName"], ov))
        for k in kernels:
            ov = intersect(f0, f1, int(k["start"]), int(k["end"]))
            if ov:
                contained_kernel_rows.append((int(k["start"]), int(k["end"]), int(k["correlationId"]), k["shortName"], ov, int(k["graphNodeId"] or 0)))
    strict_intervals = sorted(
        (max(s, l3_start), min(e, l3_end))
        for s, e, *_ in strict_rows
        if s < l3_end and e > l3_start
    )
    strict_union = 0
    strict_end = None
    for s, e in strict_intervals:
        if strict_end is None or s > strict_end:
            strict_union += e - s
        elif e > strict_end:
            strict_union += e - strict_end
        strict_end = max(strict_end or e, e)
    intervals = sorted((max(s, l3_start), min(e, l3_end)) for s, e, *_ in contained_kernel_rows)
    union = 0
    end = None
    for s, e in intervals:
        if end is None or s > end:
            union += e - s
        elif e > end:
            union += e - end
        end = max(end or e, e)
    print(
        json.dumps(
            {
                "sqlite": args.sqlite,
                "l3_range": {
                    "text": l3["text"],
                    "start_ns": l3_start,
                    "end_ns": l3_end,
                    "duration_ms": (l3_end - l3_start) / 1e6,
                },
                "a_decode_forward_ranges_overlapping_l3": len(overlapping_forwards),
                "runtime_calls_within_those_ranges": sum(
                    sum(
                        1 for r in runtime_by_tid[int(f["globalTid"])]
                        if int(f["start"]) <= int(r["start"])
                        and int(r["end"]) <= int(f["end"])
                    )
                    for f in overlapping_forwards
                ),
                "strict_runtime_correlation_matches_with_kernel": len(strict_rows),
                "strict_runtime_correlation_unique_ids": len({row[2] for row in strict_rows}),
                "strict_runtime_joined_kernel_union_ms": strict_union / 1e6,
                "kernel_activity_rows_temporally_contained_in_forward_ranges": len(contained_kernel_rows),
                "kernel_rows_with_graph_node_id": sum(1 for row in contained_kernel_rows if row[5]),
                "unmatched_runtime_launches_preserved": len(unmatched_runtime),
                "unmatched_runtime_examples": unmatched_runtime[:20],
                "contained_forward_kernel_interval_union_ms": union / 1e6,
                "l3_interval_fraction_with_contained_forward_kernel_activity": union
                / (l3_end - l3_start),
                "contained_kernel_name_counts": dict(Counter(row[3] for row in contained_kernel_rows)),
                "caveat": "Runtime correlationId joins launches to kernel activity, but this temporal overlap does not establish the B dependent-kernel critical path or hidden wait.",
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
