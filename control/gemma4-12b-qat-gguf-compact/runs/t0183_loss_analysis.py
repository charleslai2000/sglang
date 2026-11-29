#!/usr/bin/env python3
"""T018.3 §1: where does the service time go?

Reads the existing per-cell artefacts (DeviceTimer counters from the metrics dump,
the harness summary, and the per-request metrics log when present) and reports, per
cell: extend vs decode GPU seconds, GPU idle inside the bench window, prefill token
rate, repeat (cache-hit) tokens, effective decode throughput and the per-request
decode-rate distribution that bounds the real decode batch.
"""

from __future__ import annotations

import glob
import json
import os
import re
import statistics
import sys

CELLS = "/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-qat-gguf-compact/runs/cells"

PATTERNS = {
    "c8  FA2 off (T018.1)": "c8-c8-t0181fi2",
    "c8  FA2 off + expandable": "c8-c8-t0183-ctl-c8",
    "c8  FA2 on  + expandable": "c8-c8-t0183-fa2b-c8",
    "c16 FA2 off (T018.2)": "c8-c16-t0182-c16",
    "c16 FA2 on  + expandable": "c8-c16-t0183-fa2-c16",
    "c32 FA2 off (T018.2)": "c8-c32-t0182-c32",
    "c32 FA2 off + expandable": "c8-c32-t0183-ctl-c32",
    "c32 FA2 on  + expandable": "c8-c32-t0183-fa2-c32",
    "c32 baseline (T017)": "c8-c32-h1-c32",
}


def timer_seconds(path: str) -> dict:
    out = {}
    if not os.path.exists(path):
        return out
    text = open(path).read()
    for match in re.finditer(
        r'sglang:forward_execution_seconds_total\{category="(\w+)"[^}]*\}\s+([0-9.eE+-]+)',
        text,
    ):
        out[match.group(1)] = float(match.group(2))
    return out


def analyse(cell: str) -> dict:
    root = os.path.join(CELLS, cell)
    summary = json.load(open(os.path.join(root, "official-summary.json")))
    timer = timer_seconds(os.path.join(root, "timer-at-end.txt"))
    bench = summary.get("bench_duration_seconds") or 0.0
    extend = summary.get("extend_forward_seconds") or timer.get("extend", 0.0)
    decode = summary.get("decode_forward_seconds") or timer.get("decode", 0.0)
    completed = summary.get("completed_requests", 0)
    prompt_tokens = int(
        round((summary.get("official_input_token_throughput") or 0.0) * bench)
    )
    output_tokens = int(
        round((summary.get("official_output_token_throughput") or 0.0) * bench)
    )
    gpu = extend + decode
    reqs = []
    for path in glob.glob(os.path.join(root, "request-metrics", "*.log")):
        for line in open(path, errors="ignore"):
            try:
                row = json.loads(line)
            except Exception:
                continue
            if "decode_throughput" in row:
                reqs.append(row)
    rates = sorted(r["decode_throughput"] for r in reqs if r.get("decode_throughput"))
    cached = sum(r.get("cached_tokens") or 0 for r in reqs)
    out = {
        "cell": cell,
        "bench_s": round(bench, 2),
        "extend_gpu_s": round(extend, 2),
        "decode_gpu_s": round(decode, 2),
        "extend_share": round(extend / bench, 4) if bench else None,
        "decode_share": round(decode / bench, 4) if bench else None,
        "gpu_idle_s": round(bench - gpu, 2),
        "gpu_idle_share": round((bench - gpu) / bench, 4) if bench else None,
        "tps": round(summary.get("official_output_token_throughput", 0.0), 2),
        "itl_ms": round(1000 * summary.get("average_itl_s", 0.0), 2),
        "ttft_s": round(summary.get("average_ttft_s", 0.0), 2),
        "completed": completed,
        "duty_pct": summary.get("forward_duty_pct_vs_bench_window"),
        "hit_rate": round(summary.get("cache_hit_rate", 0.0), 4),
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "prefill_tok_s": round(prompt_tokens / extend, 1) if extend else None,
        "decode_tok_s": round(output_tokens / decode, 1) if decode else None,
        "repeat_prefix_tokens_hit": int(round(prompt_tokens * summary.get("cache_hit_rate", 0.0))),
        "cached_tokens": cached,
        "request_rows": len(reqs),
    }
    if rates:
        out["per_request_decode_tok_s"] = {
            "min": round(rates[0], 2),
            "p10": round(rates[int(0.1 * (len(rates) - 1))], 2),
            "median": round(statistics.median(rates), 2),
            "p90": round(rates[int(0.9 * (len(rates) - 1))], 2),
            "max": round(rates[-1], 2),
        }
        if out["decode_tok_s"]:
            out["effective_decode_batch"] = round(
                out["decode_tok_s"] / statistics.median(rates), 1
            )
    return out


def main() -> None:
    rows = []
    for label, cell in PATTERNS.items():
        root = os.path.join(CELLS, cell)
        if not os.path.isdir(root):
            print(f"{label}: missing {cell}", file=sys.stderr)
            continue
        row = analyse(cell)
        row["label"] = label
        rows.append(row)
    for row in rows:
        print(json.dumps(row, sort_keys=False))
    out = os.environ.get(
        "T0183_ANALYSIS_OUT", "/data/sglang-hicache/gemma4-12b/runs/t0183/loss-analysis.json"
    )
    with open(out, "w") as handle:
        json.dump(rows, handle, indent=1)
    print("wrote", out)


if __name__ == "__main__":
    main()
