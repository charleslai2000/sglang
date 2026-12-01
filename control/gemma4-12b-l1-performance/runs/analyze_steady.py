#!/usr/bin/env python3
"""T020.1 — collapse a steady-state cell into one comparable row.

Per phase (`rotate`, `cached`) of one cell it reads:
  * `steady-<phase>.json`      — the E4B driver's own aggregates (tokens, latency)
  * `metrics-<phase>-{before,after}.prom` — server counters, so the cache-hit rate
                                 is the *delta over that phase*, not a lifetime value
  * `gpu-<phase>.csv`          — NVML samples: SM duty cycle and memory-controller
                                 utilisation, both 500 ms
and prints/collects one row per (cell, phase). Nothing here re-implements the load.

  python analyze_steady.py [--json out.json] cell...
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t020")
COUNTERS = {
    "prompt": "sglang:prompt_tokens_total",
    "cached_device": 'sglang:cached_tokens_total{cache_source="device"',
    "generated": "sglang:generation_tokens_total",
    "retracted": "sglang:num_retracted_requests_total",
}


def counter_total(path: pathlib.Path, prefix: str) -> float | None:
    if not path.exists():
        return None
    total = None
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith(prefix):
            try:
                total = float(line.rsplit(" ", 1)[1])
            except (IndexError, ValueError):
                return None
    return total


def delta(before: pathlib.Path, after: pathlib.Path, prefix: str) -> tuple[float | None, bool]:
    """Return (delta, includes_warmup).

    Counters are registered on first use, so a phase-1 `before` scrape can be
    missing them entirely. In that case the delta is taken from zero and flagged,
    which is honest about the 20 s warmup being inside the number.
    """
    a, b = counter_total(before, prefix), counter_total(after, prefix)
    if b is None:
        return None, False
    if a is None:
        return b, True
    return b - a, False


def gpu_stats(path: pathlib.Path) -> dict:
    util, mem, used = [], [], []
    if not path.exists():
        return {}
    for line in path.read_text(errors="replace").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            util.append(float(parts[1]))
            mem.append(float(parts[2]))
            used.append(float(parts[3]))
        except ValueError:
            continue
    if not util:
        return {}
    return {
        "gpu_samples": len(util),
        "sm_duty_pct": round(sum(util) / len(util), 1),
        "sm_busy_frac_pct": round(
            100.0 * sum(1 for u in util if u > 50) / len(util), 1
        ),
        "sm_peak_pct": round(max(util), 0),
        "memctrl_pct": round(sum(mem) / len(mem), 1),
        "memctrl_peak_pct": round(max(mem), 0),
        "mem_used_mib": round(sum(used) / len(used), 0),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cells", nargs="*")
    ap.add_argument("--json", default=str(DATA / "steady-analysis.json"))
    args = ap.parse_args()
    cells = args.cells or sorted(
        p.name for p in DATA.glob("t0201-steady*") if (p / "manifest.txt").exists()
    )

    rows = []
    for tag in cells:
        cell = DATA / tag
        manifest = (cell / "manifest.txt").read_text(errors="replace")
        m = re.search(r"chunk=(\d+)", manifest)
        chunk = int(m.group(1)) if m else None
        for phase in ("rotate", "cached"):
            run = cell / f"steady-{phase}.json"
            if not run.exists():
                continue
            d = json.loads(run.read_text())
            row = {
                "cell": tag,
                "chunk": chunk,
                "phase": phase,
                "output_tps": round(d.get("output_tps") or 0.0, 2),
                "output_tokens": d.get("output_tokens"),
                "requests": d.get("requests"),
                "errors": d.get("errors"),
                "latency_p50_s": round(d.get("latency_p50_s") or 0.0, 2),
                "latency_p95_s": round(d.get("latency_p95_s") or 0.0, 2),
                "inflight": round(d.get("mean_inflight_requests") or 0.0, 2),
            }
            before = cell / f"metrics-{phase}-before.prom"
            after = cell / f"metrics-{phase}-after.prom"
            prompt, warm = delta(before, after, COUNTERS["prompt"])
            cached, _ = delta(before, after, COUNTERS["cached_device"])
            generated, _ = delta(before, after, COUNTERS["generated"])
            retracted, _ = delta(before, after, COUNTERS["retracted"])
            row["prompt_tokens"] = prompt
            row["cached_tokens_device"] = cached
            row["generated_tokens"] = generated
            row["retracted"] = retracted
            row["includes_warmup"] = warm
            if prompt:
                row["hit_pct"] = round(100.0 * (cached or 0.0) / prompt, 2)
                # Advance shaping: of the tokens that must actually be prefilled,
                # how many did the server have to compute?
                row["computed_tokens"] = prompt - (cached or 0.0)
                if row["computed_tokens"] > 0 and row["output_tps"]:
                    row["computed_tps"] = round(row["computed_tokens"] / 90.0, 1)
            row.update(gpu_stats(cell / f"gpu-{phase}.csv"))
            rows.append(row)

    pathlib.Path(args.json).write_text(json.dumps(rows, indent=2) + "\n")
    print(
        "| cell | chunk | phase | out tok/s | p50 s | p95 s | inflight "
        "| prompt tok | hit % | retracted | SM duty % | memctrl % |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(
            f"| {r['cell']} | {r['chunk']} | {r['phase']} | {r['output_tps']} "
            f"| {r['latency_p50_s']} | {r['latency_p95_s']} | {r['inflight']} "
            f"| {r.get('prompt_tokens')} | {r.get('hit_pct')} | {r.get('retracted')} "
            f"| {r.get('sm_duty_pct')} | {r.get('memctrl_pct')} |"
        )
    print(f"\njson: {args.json}")


if __name__ == "__main__":
    main()
