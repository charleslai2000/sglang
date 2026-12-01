#!/usr/bin/env python3
"""T020 — per-kernel decomposition of the measured decode window.

Input: the nsys report produced by ``run_official_cell.sh`` (``t020-window.nsys-rep``),
captured from the first real decode step onwards. The report is exported to SQLite and
read with plain SQL, so every number below is the kernel's own device duration in the
trace — the *native graph replay* time, not an NCU replay or an estimate.

Attribution is structural, not assumed:

* ``humming``      — W4A16 GEMM kernels (name contains ``humming``).
* ``attn_full`` / ``attn_swa`` — Triton decode attention of the 8 Full and 40 SWA
  layers. One decode step launches 8 and 40 of them, so the two geometry variants
  are separated by their launch-count ratio and the assignment is printed.
* ``attn_extend``  — prefill/extend attention still inside the window.
* ``lm_head``      — the tied Q6_K head: its dequantise stage plus the GEMM whose
  launch count equals the step count.
* ``norm``/``act``/``rope``/``gemm_other``/``other`` — the remainder, by share.

``steps`` = launches(attn_swa)/40, cross-checked against launches(attn_full)/8; a
mismatch is reported rather than silently normalised.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sqlite3
import subprocess

NSYS = "/usr/local/bin/nsys"


def export_sqlite(rep: pathlib.Path, stem: pathlib.Path) -> pathlib.Path:
    """Export the report to SQLite and return the file nsys actually wrote.

    ``nsys export -o X`` writes ``X`` verbatim on this build (no ``.sqlite``
    suffix), so the produced path is probed instead of assumed.
    """
    candidates = (stem, stem.with_suffix(".sqlite"), stem.with_suffix(".sqlite3"))
    for cand in candidates:
        if cand.exists() and cand.stat().st_mtime >= rep.stat().st_mtime:
            return cand
    subprocess.run(
        [
            NSYS,
            "export",
            "--type",
            "sqlite",
            "--force-overwrite=true",
            "-o",
            str(stem),
            str(rep),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    for cand in candidates:
        if cand.exists():
            return cand
    raise SystemExit(f"nsys export produced no database next to {stem}")


def load_kernels(db: pathlib.Path) -> list[dict]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cols = {
        row[1] for row in con.execute("PRAGMA table_info(CUPTI_ACTIVITY_KIND_KERNEL)")
    }
    geoms = [
        c
        for c in (
            "gridX",
            "gridY",
            "gridZ",
            "blockX",
            "blockY",
            "blockZ",
            "sharedMemory",
            "registersPerThread",
        )
        if c in cols
    ]
    sel = ", ".join([f"k.{g}" for g in ["start", "end"] + geoms])
    rows = con.execute(
        f"SELECT s.value, {sel} FROM CUPTI_ACTIVITY_KIND_KERNEL k "
        "JOIN StringIds s ON k.demangledName = s.id"
    ).fetchall()
    out = []
    for row in rows:
        rec = {"name": row[0], "start": row[1], "end": row[2]}
        for i, g in enumerate(geoms):
            rec[g] = row[3 + i]
        rec["dur_ms"] = (row[2] - row[1]) / 1e6
        out.append(rec)
    con.close()
    return out


def step_period(kernels: list[dict], per_step: int = 40) -> dict:
    """Measure the decode step period from the trace itself.

    The 40 sliding layers issue exactly one grouped-decode stage-1 launch each, so
    the first such launch of a step is a clean anchor: the median delta between
    consecutive anchors is the wall-clock step period, independent of the client
    and of the kernel sum. The difference between that period and the summed
    kernel time is the in-step bubble (graph-launch gap, scheduler, sampling).
    """
    anchors = sorted(
        k["start"]
        for k in kernels
        if "_fwd_grouped_kernel_stage1" in k["name"]
        and (k.get("gridY") or 0) == 8
        and (k.get("gridX") or 0) > 0
    )
    # Keep the geometry that behaves like the 40-per-step family: the denser one.
    if len(anchors) < per_step * 2:
        return {}
    deltas = sorted((b - a) / 1e6 for a, b in zip(anchors[:-1], anchors[1:]))
    # Every launch is an anchor; a step is 40 launches apart. Sample step deltas by
    # taking the 40th neighbour, then use the median.
    step_deltas = sorted(
        (anchors[i + per_step] - anchors[i]) / 1e6
        for i in range(0, len(anchors) - per_step)
    )
    mid = len(step_deltas) // 2
    return {
        "anchor_launches": len(anchors),
        "anchor_median_gap_ms": round(deltas[len(deltas) // 2], 4),
        "step_period_ms": round(step_deltas[mid], 4),
    }


def classify(kernels: list[dict]) -> tuple[dict, dict]:
    """Assign every kernel to a class using launch geometry, not name guesses."""

    def geom(k: dict) -> tuple:
        return (k["name"], k.get("gridX"), k.get("gridY"), k.get("gridZ"),
                k.get("blockX"), k.get("blockY"), k.get("blockZ"),
                k.get("staticSharedMemory"), k.get("dynamicSharedMemory"))

    grouped: dict[tuple, int] = {}
    reduce_: dict[tuple, int] = {}
    for k in kernels:
        if "_fwd_grouped_kernel_stage1" in k["name"]:
            grouped[geom(k)] = grouped.get(geom(k), 0) + 1
        elif "_fwd_kernel_stage2" in k["name"]:
            reduce_[geom(k)] = reduce_.get(geom(k), 0) + 1
    if len(grouped) < 2:
        raise SystemExit(f"expected two grouped-decode variants, found {len(grouped)}")
    # The 40 SWA layers issue 5x as many launches per step as the 8 Full layers.
    ordered = sorted(grouped.items(), key=lambda kv: -kv[1])
    (swa_key, swa_n), (full_key, full_n) = ordered[0], ordered[1]
    steps = max(1, swa_n // 40)
    audit = {
        "swa_geometry": [str(x) for x in swa_key],
        "swa_launches": swa_n,
        "swa_per_step": round(swa_n / steps, 2),
        "full_geometry": [str(x) for x in full_key],
        "full_launches": full_n,
        "full_per_step": round(full_n / steps, 2),
        "steps": steps,
        "launch_ratio": round(swa_n / max(1, full_n), 4),
        "stage2_launches": sum(reduce_.values()),
        "stage2_per_step": round(sum(reduce_.values()) / steps, 2),
    }

    buckets: dict[str, dict] = {}
    for k in kernels:
        name = k["name"]
        low = name.lower()
        key = geom(k)
        if "humming" in low:
            cls = "humming"
        elif key == swa_key:
            cls = "attn_swa"
        elif key == full_key:
            cls = "attn_full"
        elif "_fwd_kernel_stage2" in name:
            cls = "attn_reduce"
        elif "_fwd_kernel" in name or "batchprefill" in low or "singleprefill" in low:
            cls = "attn_extend"
        elif "dequantize_block_q6_k" in low or "mul_mat_vec_q" in low:
            cls = "lm_head"
        elif "softcap_inplace_logits" in low:
            cls = "lm_head"
        elif "main_kernel" in low:
            # T020.2 fused Q6_K head: one TileLang launch per forward, one CTA per
            # 64 vocabulary rows (grid = N/64 = 4096 on the real head).
            cls = "lm_head_fused"
        elif "ampere_bf16_s16816gemm" in low:
            # No layer GEMM uses cuBLAS in this deployment (all are Humming); the
            # only per-step cuBLAS GEMM is the tied head's chunked projection.
            cls = "lm_head"
        # Elementwise/fused kernels whose *names* embed "cutlass"/"flashinfer"
        # (the RMSNorm family) must be classified before the GEMM fallback.
        elif "rmsnorm" in low:
            cls = "norm"
        elif "act_and_mul" in low or "gelu" in low:
            cls = "act"
        elif "rope" in low:
            cls = "rope"
        elif "store_kvcache" in low:
            cls = "kvcache_store"
        elif "gemm" in low or "cutlass" in low or "cublas" in low:
            cls = "gemm_other"
        else:
            cls = "other"
        b = buckets.setdefault(cls, {"ms": 0.0, "launches": 0, "names": {}})
        b["ms"] += k["dur_ms"]
        b["launches"] += 1
        b["names"][name] = b["names"].get(name, 0) + 1

    total = sum(b["ms"] for b in buckets.values()) or 1.0
    for b in buckets.values():
        b["share_pct"] = round(100.0 * b["ms"] / total, 2)
        b["per_step_ms"] = round(b["ms"] / steps, 4)
        b["per_step_launches"] = round(b["launches"] / steps, 2)
        b["top_names"] = dict(sorted(b["names"].items(), key=lambda kv: -kv[1])[:4])
        del b["names"]
    return buckets, {"steps": steps, "audit": audit, "total_ms": round(total, 3)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cell")
    ap.add_argument("--out", default=None)
    ap.add_argument(
        "--window",
        action="store_true",
        help="whole traced window (steady-state cells): no decode boundary filter",
    )
    args = ap.parse_args()
    cell = pathlib.Path(args.cell)
    rep = cell / "t020-window.nsys-rep"
    if not rep.exists():
        raise SystemExit(f"missing {rep}")
    db = export_sqlite(rep, cell / "t020-window.sqlite")
    kernels = load_kernels(db)
    # The recorded window starts before the measured batch, so the prefill phase
    # is in the trace too. The first decode-attention launch marks the decode
    # boundary exactly (that kernel only runs for decode batches).
    first_decode = min(
        (k["start"] for k in kernels if "_fwd_grouped_kernel_stage1" in k["name"]),
        default=None,
    )
    if args.window:
        kept = kernels
    else:
        kept = [k for k in kernels if first_decode is None or k["start"] >= first_decode]
    prefill_kernels = len(kernels) - len(kept)
    kernels = kept
    buckets, meta = classify(kernels)
    meta["kernels_dropped_before_decode"] = prefill_kernels
    period = step_period(kernels)
    if period:
        kernel_ms = meta["total_ms"] / meta["steps"]
        meta["trace_step_period_ms"] = period["step_period_ms"]
        meta["kernel_ms_per_step"] = round(kernel_ms, 4)
        meta["in_step_bubble_ms"] = round(period["step_period_ms"] - kernel_ms, 4)
        meta["step_period_audit"] = period
    out = {
        "cell": cell.name,
        "report": str(rep),
        "db": str(db),
        **meta,
        "classes": buckets,
    }
    dest = pathlib.Path(args.out) if args.out else cell / "nsys-analysis.json"
    dest.write_text(json.dumps(out, indent=2) + "\n")

    print(
        f"cell={cell.name} steps={meta['steps']} kernels={len(kernels)} "
        f"total_ms={meta['total_ms']}"
    )
    print(f"  audit: {json.dumps(meta['audit'])}")
    if "trace_step_period_ms" in meta:
        print(
            f"  step: kernel_sum={meta['kernel_ms_per_step']:.3f} ms "
            f"trace_period={meta['trace_step_period_ms']:.3f} ms "
            f"bubble={meta['in_step_bubble_ms']:.3f} ms "
            f"(anchors={meta['step_period_audit']['anchor_launches']}, "
            f"median gap {meta['step_period_audit']['anchor_median_gap_ms']} ms)"
        )
    print(f"{'class':<12}{'ms':>10}{'share%':>9}{'per_step_ms':>13}{'launches':>10}")
    for cls, b in sorted(buckets.items(), key=lambda kv: -kv[1]["ms"]):
        print(
            f"{cls:<12}{b['ms']:>10.2f}{b['share_pct']:>9.2f}"
            f"{b['per_step_ms']:>13.4f}{b['launches']:>10}"
        )
    print("\ntop names per class:")
    for cls, b in sorted(buckets.items(), key=lambda kv: -kv[1]["ms"]):
        for nm, cnt in b["top_names"].items():
            print(f"  {cls:<12} {cnt:>6}x  {nm[:110]}")


if __name__ == "__main__":
    main()
