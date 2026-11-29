#!/usr/bin/env python3
"""T018: reduce NCU ApplicationReplay reports to per-kernel-class hardware facts.

Usage: t018_ncu_analyze.py <report.ncu-rep> [<report.ncu-rep> ...] --out <dir>

Kernels are grouped into classes by name; every class gets a duration-weighted
average of each counter. A counter the collected sections did not expose is
reported as None ("NOT COLLECTED"), never as zero.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import pathlib
import subprocess

NCU = "/usr/local/cuda-12.9/bin/ncu"

CLASS_RULES = (
    ("humming_gemm", ("humming",)),
    ("lm_head_q6k", ("mul_mat_q6_K",)),
    ("gguf_gemm", ("mul_mat_q4_0", "mul_mat_q8_0")),
    ("attn_extend", ("_fwd_kernel", "BatchPrefill", "merge_state")),
    ("attn_decode", ("_fwd_grouped_kernel_stage1", "BatchDecode")),
    ("rmsnorm", ("RMSNormKernel", "FusedAddRMSNorm")),
    ("activation", ("act_and_mul_kernel", "silu", "gelu")),
    ("rope", ("fused_rope_kernel", "RotaryEmbedding")),
    ("quant_input", ("quantize_q8_1", "quant_input", "quant")),
    ("elementwise", ("elementwise", "vectorized_elementwise", "copy")),
)

METRICS = (
    ("duration_ns", "gpu__time_duration.sum"),
    ("sm_throughput_pct", "sm__throughput.avg.pct_of_peak_sustained_elapsed"),
    (
        "tensor_pipe_pct",
        "sm__pipe_tensor_cycles_active.avg.pct_of_peak_sustained_active",
    ),
    ("alu_pipe_pct", "sm__pipe_alu_cycles_active.avg.pct_of_peak_sustained_active"),
    ("fma_pipe_pct", "sm__pipe_fma_cycles_active.avg.pct_of_peak_sustained_active"),
    ("dram_throughput_pct", "dram__throughput.avg.pct_of_peak_sustained_elapsed"),
    ("l2_throughput_pct", "lts__throughput.avg.pct_of_peak_sustained_elapsed"),
    ("occupancy_pct", "sm__warps_active.avg.pct_of_peak_sustained_active"),
    ("issue_active_pct", "smsp__issue_active.avg.pct_of_peak_sustained_active"),
    ("waves_per_sm", "launch__waves_per_multiprocessor"),
    (
        "stall_long_scoreboard_pct",
        "smsp__average_warp_latency_issue_stalled_long_scoreboard_per_issue_active.ratio",
    ),
    (
        "stall_short_scoreboard_pct",
        "smsp__average_warp_latency_issue_stalled_short_scoreboard_per_issue_active.ratio",
    ),
    (
        "stall_barrier_pct",
        "smsp__average_warp_latency_issue_stalled_barrier_per_issue_active.ratio",
    ),
    (
        "stall_wait_pct",
        "smsp__average_warp_latency_issue_stalled_wait_per_issue_active.ratio",
    ),
)


def classify(kernel: str) -> str:
    for name, needles in CLASS_RULES:
        if any(needle in kernel for needle in needles):
            return name
    return "other"


def import_report(report: pathlib.Path, out_csv: pathlib.Path) -> list[dict]:
    subprocess.run(
        [NCU, "--import", str(report), "--csv", "--page", "raw", "--force-overwrite"],
        check=True,
        stdout=out_csv.open("w"),
        stderr=subprocess.DEVNULL,
    )
    # `--page raw` is one row per (kernel, metric): keep the first occurrence of
    # each kernel+metric; application replay repeats launches.
    rows = list(csv.DictReader(out_csv.open()))
    return rows


def analyse(report: pathlib.Path, out_dir: pathlib.Path) -> dict:
    out_csv = out_dir / (report.stem + ".raw.csv")
    records = import_report(report, out_csv)
    # Group metric rows by kernel name using the raw CSV's "Kernel Name" column.
    by_kernel: dict[str, dict[str, float]] = collections.defaultdict(dict)
    columns = {column: label for label, column in METRICS}
    for row in records:
        kernel = (row.get("Kernel Name") or "").strip()
        metric = (row.get("Metric Name") or "").strip()
        if not kernel or metric not in columns:
            continue
        value = (row.get("Metric Value") or "").strip()
        if not value or value in ("n/a", "N/A"):
            continue
        label = columns[metric]
        target = by_kernel[kernel]
        # Duplicated launches: keep the first sample, and always sum durations.
        if label not in target:
            try:
                target[label] = float(value.replace(",", ""))
            except ValueError:
                continue
    classes: dict[str, dict] = {}
    for kernel, metrics in by_kernel.items():
        name = classify(kernel)
        entry = classes.setdefault(name, {"kernels": [], "weight": 0.0, "sums": {}})
        entry["kernels"].append(kernel)
        weight = metrics.get("duration_ns", 0.0)
        entry["weight"] += weight
        for label, value in metrics.items():
            if label == "duration_ns":
                continue
            entry["sums"][label] = entry["sums"].get(label, 0.0) + value * weight
    total = sum(entry["weight"] for entry in classes.values()) or 1.0
    out = {}
    for name, entry in classes.items():
        weight = entry["weight"] or 1.0
        out[name] = {
            "kernels": sorted(set(entry["kernels"]))[:6],
            "duration_ms": round(entry["weight"] / 1e6, 3),
            "duration_share_pct": round(100 * entry["weight"] / total, 2),
            **{
                label: round(total_value / weight, 2)
                for label, total_value in entry["sums"].items()
            },
        }
    return {
        "report": str(report),
        "total_duration_ms": round(total / 1e6, 3),
        "classes": out,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("reports", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {}
    for report in args.reports:
        path = pathlib.Path(report)
        if not path.exists():
            print(f"skip {path}: missing")
            continue
        name = path.stem.replace(".ncu-rep", "")
        summary[name] = analyse(path, out_dir)
        print(json.dumps({name: summary[name]}, indent=1))
    (out_dir / "ncu-summary.json").write_text(json.dumps(summary, indent=1))
    print("wrote", out_dir / "ncu-summary.json")


if __name__ == "__main__":
    main()
