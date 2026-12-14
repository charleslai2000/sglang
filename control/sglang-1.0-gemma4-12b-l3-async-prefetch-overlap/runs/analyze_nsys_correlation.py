#!/usr/bin/env python3
"""Attribute CUDA activity in selected A forwards using Runtime correlation IDs.

NVTX forward RID membership and L3 RID selection use exact comma-separated set
membership. Runtime launches join kernel rows on (globalPid, correlationId).
Intervals are clipped to both the selected forward range and L3-read range,
then merged as a union. Unmatched Runtime launches remain explicitly counted;
CUDA Graph node internals are not inferred or chased.

Usage:
  python analyze_nsys_correlation.py nsys.sqlite \
    --l3-rid t001-4096-r1-l3-B-target \
    --a-rid t001-4096-r1-l3-A-stream
"""

import argparse
import json
import sqlite3
from collections import defaultdict


def exact_rids(text):
    """Extract exact RID set from a marker's `rid=...` field."""
    for part in text.split():
        if part.startswith("rid="):
            return set(filter(None, part[4:].split(",")))
    return set()


def overlap(a0, a1, b0, b1):
    lo, hi = max(a0, b0), min(a1, b1)
    return (lo, hi) if lo < hi else None


def merged_duration(intervals):
    total = 0
    end = None
    for start, stop in sorted(intervals):
        if end is None or start > end:
            total += stop - start
        elif stop > end:
            total += stop - end
        end = max(end if end is not None else stop, stop)
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sqlite")
    parser.add_argument("--l3-rid", required=True)
    parser.add_argument("--a-rid", required=True)
    args = parser.parse_args()

    db = sqlite3.connect(args.sqlite)
    db.row_factory = sqlite3.Row
    markers = db.execute(
        "SELECT start,end,text,globalTid FROM NVTX_EVENTS "
        "WHERE text LIKE 'sglang.forward %' OR text LIKE 'sglang.l3_read %'"
    ).fetchall()
    l3_matches = [
        row
        for row in markers
        if row["text"].startswith("sglang.l3_read ")
        and args.l3_rid in exact_rids(row["text"])
    ]
    if len(l3_matches) != 1:
        raise SystemExit(
            f"expected one exact L3 RID marker for {args.l3_rid!r}; "
            f"found {len(l3_matches)}"
        )
    l3 = l3_matches[0]
    l3_start, l3_end = int(l3["start"]), int(l3["end"])

    a_forwards = [
        row
        for row in markers
        if row["text"].startswith("sglang.forward ")
        and args.a_rid in exact_rids(row["text"])
        and "forward_mode=DECODE" in row["text"]
        and overlap(int(row["start"]), int(row["end"]), l3_start, l3_end)
    ]
    if not a_forwards:
        raise SystemExit("no exact-A decode forward ranges intersect the L3 range")

    tids = sorted({int(row["globalTid"]) for row in a_forwards})
    qmarks = ",".join("?" for _ in tids)
    runtime_rows = db.execute(
        f"SELECT start,end,globalTid,correlationId,nameId,returnValue "
        f"FROM CUPTI_ACTIVITY_KIND_RUNTIME WHERE globalTid IN ({qmarks})",
        tids,
    ).fetchall()
    # Nsight globalTid's low 24 bits identify the thread; clearing them gives
    # globalPid as represented in CUDA activity tables.
    global_pid_by_tid = {tid: tid & ~0xFFFFFF for tid in tids}
    runtime_by_tid = defaultdict(list)
    for row in runtime_rows:
        runtime_by_tid[int(row["globalTid"])].append(row)

    global_pids = sorted(set(global_pid_by_tid.values()))
    qmarks = ",".join("?" for _ in global_pids)
    kernel_rows = db.execute(
        f"SELECT start,end,globalPid,correlationId,shortName "
        f"FROM CUPTI_ACTIVITY_KIND_KERNEL WHERE globalPid IN ({qmarks})",
        global_pids,
    ).fetchall()
    kernels_by_key = defaultdict(list)
    for row in kernel_rows:
        kernels_by_key[(int(row["globalPid"]), int(row["correlationId"]))].append(row)

    clipped_intervals = []
    matched_runtime_calls = 0
    unmatched_runtime_calls = []
    matched_pairs = set()
    matched_kernel_rows = set()
    for forward in a_forwards:
        fstart, fend = int(forward["start"]), int(forward["end"])
        f_l3 = overlap(fstart, fend, l3_start, l3_end)
        if f_l3 is None:
            continue
        tid = int(forward["globalTid"])
        global_pid = global_pid_by_tid[tid]
        for runtime in runtime_by_tid[tid]:
            if not (fstart <= int(runtime["start"]) and int(runtime["end"]) <= fend):
                continue
            matched_runtime_calls += 1
            corr = int(runtime["correlationId"])
            key = (global_pid, corr)
            kernels = kernels_by_key.get(key, [])
            if not kernels:
                unmatched_runtime_calls.append(
                    {
                        "globalPid": global_pid,
                        "correlationId": corr,
                        "runtime_start_ns": int(runtime["start"]),
                        "runtime_end_ns": int(runtime["end"]),
                        "forward": forward["text"],
                    }
                )
                continue
            matched_pairs.add(key)
            for kernel in kernels:
                clipped = overlap(
                    max(f_l3[0], int(kernel["start"])),
                    min(f_l3[1], int(kernel["end"])),
                    f_l3[0],
                    f_l3[1],
                )
                if clipped is not None:
                    clipped_intervals.append(clipped)
                    matched_kernel_rows.add(
                        (
                            int(kernel["globalPid"]),
                            int(kernel["correlationId"]),
                            int(kernel["start"]),
                            int(kernel["end"]),
                        )
                    )

    duration = l3_end - l3_start
    union_ns = merged_duration(clipped_intervals)
    result = {
        "sqlite": args.sqlite,
        "matching": "exact RID set; CUDA Runtime/kernel (globalPid, correlationId)",
        "l3_range": {
            "text": l3["text"],
            "start_ns": l3_start,
            "end_ns": l3_end,
            "duration_ms": duration / 1e6,
        },
        "exact_a_decode_forward_ranges_intersecting_l3": len(a_forwards),
        "runtime_calls_in_selected_forward_ranges": matched_runtime_calls,
        "runtime_kernel_join_pairs_with_activity": len(matched_pairs),
        "matched_kernel_activity_rows_intersecting_clipped_ranges": len(
            matched_kernel_rows
        ),
        "unmatched_runtime_calls_preserved": len(unmatched_runtime_calls),
        "unmatched_runtime_examples": unmatched_runtime_calls[:25],
        "clipped_kernel_intervals_before_union": len(clipped_intervals),
        "clipped_kernel_interval_union_ms": union_ns / 1e6,
        "l3_interval_fraction_with_correlated_kernel_activity": union_ns / duration,
        "cuda_graph_node_followup": "not performed by design",
        "caveat": (
            "This reports correlated GPU activity within exact A forward ranges "
            "during B's software-observed L3 read; it does not establish B's "
            "dependent-kernel critical path, hidden wait, causality, or trace perturbation."
        ),
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
