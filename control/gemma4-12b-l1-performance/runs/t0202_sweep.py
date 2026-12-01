#!/usr/bin/env python3
"""T020.2 — tuning sweep for the fused Q6_K head kernel.

For each config: full-head correctness against the deployed chunked path and a
timed run on the real tensor at the fixed M=32 / N=262144 / K=3840 shape.

  python t0202_sweep.py --configs 32x64x256x128x1,32x128x256x256x1 ...
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from t0202_fused_q6k_head import build, views  # noqa: E402
from t0202_q6k_reference import load_head_views  # noqa: E402

OUT = "/data/sglang-hicache/gemma4-12b/runs/t0202/sweep.json"


def parse(s: str):
    bm, bn, bk, th, st = (int(x) for x in s.split("x"))
    return bm, bn, bk, th, st


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--configs",
        default="32x64x256x128x1,32x128x256x256x1,32x64x256x128x2,32x128x256x128x1",
    )
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--iters", type=int, default=20)
    args = ap.parse_args()

    torch.cuda.set_device(0)
    qweight, K, qtype, N, block_size, type_size = load_head_views()
    u8, i8, f16 = views(qweight)
    x = torch.randn(args.batch, K, device="cuda", dtype=torch.bfloat16) * 0.5

    from sglang.srt.layers.quantization.gguf import chunked_dequant_mul_mat

    ref = chunked_dequant_mul_mat(x, qweight, qtype).float()
    ref_ms = None
    for _ in range(3):
        chunked_dequant_mul_mat(x, qweight, qtype)
    torch.cuda.synchronize()
    s, e = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
    s.record()
    for _ in range(args.iters):
        chunked_dequant_mul_mat(x, qweight, qtype)
    e.record()
    torch.cuda.synchronize()
    ref_ms = s.elapsed_time(e) / args.iters
    print(f"deployed chunked: {ref_ms:.3f} ms", flush=True)

    rows = []
    for cfg in args.configs.split(","):
        bm, bn, bk, th, st = parse(cfg)
        try:
            fn = build(N, K, bm, bn, bk, th, st)
            got = fn(x, u8, i8, f16).float()
            diff = (got - ref).abs()
            dmax = diff.max().item()
            rel = dmax / ref.abs().max().item()
            for _ in range(3):
                fn(x, u8, i8, f16)
            torch.cuda.synchronize()
            s.record()
            for _ in range(args.iters):
                fn(x, u8, i8, f16)
            e.record()
            torch.cuda.synchronize()
            ms = s.elapsed_time(e) / args.iters
            row = {
                "cfg": cfg,
                "ms": round(ms, 3),
                "speedup": round(ref_ms / ms, 3),
                "packed_gbs": round(qweight.numel() / (ms / 1e3) / 1e9, 1),
                "max_abs_vs_deployed": round(dmax, 6),
                "rel_vs_deployed": round(rel, 6),
            }
            print(
                f"{cfg:<22} {ms:7.3f} ms  {ref_ms / ms:5.2f}x  "
                f"{row['packed_gbs']:6.1f} GB/s  maxdiff {dmax:.5f} (rel {rel:.2e})",
                flush=True,
            )
            del got, diff
        except Exception as exc:  # keep sweeping: one bad config must not stop the rest
            row = {"cfg": cfg, "error": repr(exc)[:300]}
            print(f"{cfg:<22} FAILED {exc}", flush=True)
        rows.append(row)
        torch.cuda.empty_cache()

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as handle:
        json.dump(
            {"deployed_chunked_ms": round(ref_ms, 3), "rows": rows}, handle, indent=2
        )
    print("wrote", OUT)


if __name__ == "__main__":
    main()
