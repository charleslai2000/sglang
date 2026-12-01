#!/usr/bin/env python3
"""T020 — device memory roofline on this RTX 3090, for interpreting the kernel accounting.

No model, no service, no kernel of the deployment is modified: this only streams
plain tensors through standard torch ops so that the "effective bandwidth" quoted
for the decode kernels can be compared with what the card actually sustains for
the same access *shape* (read-only stream, read+write stream, narrow->wide
materialisation).

  python bw_probe.py [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import pathlib

import torch

GiB = 1024**3


def timed(fn, iters: int = 12, warmup: int = 3) -> float:
    """Return the best wall time in seconds (best-of, after warmup)."""
    for _ in range(warmup):
        fn()
    torch.cuda.synchronize()
    best = float("inf")
    start = torch.cuda.Event(enable_timing=True)
    end = torch.cuda.Event(enable_timing=True)
    for _ in range(iters):
        start.record()
        fn()
        end.record()
        torch.cuda.synchronize()
        best = min(best, start.elapsed_time(end) / 1e3)
    return best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--json", default="/data/sglang-hicache/gemma4-12b/runs/t020/bw-probe.json"
    )
    ap.add_argument("--gib", type=float, default=2.0)
    args = ap.parse_args()

    torch.cuda.set_device(0)
    n = int(args.gib * GiB)
    rows = []

    # 1. read-only stream, bf16 (the shape of an attention/GEMM weight read).
    src_bf16 = torch.ones(n // 2, dtype=torch.bfloat16, device="cuda")
    t = timed(lambda: torch.sum(src_bf16))
    rows.append(("read-only stream, bf16", n, t, "read"))

    # 2. read-only stream, uint8 (the shape of the packed GGUF weight read).
    src_u8 = torch.ones(n, dtype=torch.uint8, device="cuda")
    t = timed(lambda: torch.sum(src_u8))
    rows.append(("read-only stream, uint8", n, t, "read"))

    # 3. device copy: reads N and writes N (the D2D part of the LM head pipeline).
    dst_bf16 = torch.empty_like(src_bf16)
    t = timed(lambda: dst_bf16.copy_(src_bf16))
    rows.append(("device copy, bf16", 2 * n, t, "read+write"))

    # 4. narrow -> wide materialisation: read packed bytes, write bf16 (exactly the
    #    traffic shape of the chunked LM head's dequantise step).
    half = n // 2
    src_u8_half = src_u8[:half]
    t = timed(lambda: src_u8_half.to(torch.bfloat16))
    traffic = half + 2 * half  # read uint8, write bf16 (2 bytes/elt)
    rows.append(("uint8 -> bf16 materialise", traffic, t, "read+write"))

    out = {
        "device": torch.cuda.get_device_name(0),
        "torch": torch.__version__,
        "rows": [
            {
                "name": name,
                "traffic_bytes": int(traffic),
                "best_ms": round(t * 1e3, 3),
                "gbps": round(traffic / t / 1e9, 1),
                "mode": mode,
            }
            for name, traffic, t, mode in rows
        ],
    }
    pathlib.Path(args.json).write_text(json.dumps(out, indent=2) + "\n")

    print(f"{out['device']}  torch {out['torch']}")
    print(f"{'shape':<28}{'traffic GiB':>13}{'best ms':>10}{'GB/s':>9}")
    for r in out["rows"]:
        print(
            f"{r['name']:<28}{r['traffic_bytes'] / GiB:>13.2f}"
            f"{r['best_ms']:>10.2f}{r['gbps']:>9.1f}"
        )
    print(f"json: {args.json}")


if __name__ == "__main__":
    main()
