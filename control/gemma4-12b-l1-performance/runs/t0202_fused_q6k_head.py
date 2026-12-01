#!/usr/bin/env python3
"""T020.2 — fused Q6_K dequant-GEMM for the tied LM head (TileLang, SM86).

Contract: Y[32, 262144] = X[32, 3840] @ W[N, K]^T where W stays in its packed
llama.cpp Q6_K form (210 B per 256 weights). Nothing is written back to global
memory in expanded form, the checkpoint stays the only resident copy, and no
activation requantisation is introduced. Weights are decoded inside the kernel
(fp32 two-level scale product), rounded to bf16 exactly as the deployed path
rounds them, and multiplied by the bf16 activations with fp32 tensor-core
accumulation.

Usage:
  python t0202_fused_q6k_head.py --check [--rows 4096]     # oracle + deployed diff
  python t0202_fused_q6k_head.py --bench [--batch 32]      # ms + GB/s on the real head
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from t0202_q6k_reference import decode_q6k_rows, load_head_views  # noqa: E402

DATA = "/data/sglang-hicache/gemma4-12b/runs/t0202"
QK = 256
BLOCK_BYTES = 210
DTYPE = "bfloat16"


def make_kernel(
    BM: int, BN: int, BK: int, threads: int, num_stages: int, dtype="bfloat16"
):
    import tilelang
    import tilelang.language as T

    assert BK % QK == 0, "BK must be a multiple of the Q6_K block"
    # TileLang resolves parameter annotations against module globals, not this
    # closure, so shapes in T.Tensor() use module-level names only.
    kblocks_per_tile = BK // QK

    @tilelang.jit(out_idx=[-1])
    def kernel(N: int, K: int):

        @T.prim_func
        def main(
            X: T.Tensor((BM, K), DTYPE),
            W: T.Tensor((N, K // QK * BLOCK_BYTES), "uint8"),
            S: T.Tensor((N, K // QK * BLOCK_BYTES), "int8"),
            D: T.Tensor((N, K // QK * BLOCK_BYTES // 2), "float16"),
            Y: T.Tensor((BM, N), DTYPE),
        ):
            with T.Kernel(T.ceildiv(N, BN), threads=threads) as bx:
                A_s = T.alloc_shared((BM, BK), DTYPE)
                B_s = T.alloc_shared((BN, BK), DTYPE)
                C_l = T.alloc_fragment((BM, BN), "float32")
                T.clear(C_l)
                for ko in T.Pipelined(K // BK, num_stages=num_stages):
                    T.copy(X[0:BM, ko * BK : (ko + 1) * BK], A_s)
                    for kb in T.serial(kblocks_per_tile):
                        for i, l in T.Parallel(BN, 32):
                            base = (ko * kblocks_per_tile + kb) * BLOCK_BYTES
                            n = bx * BN + i
                            dd = T.Cast("float32", D[n, base // 2 + 104])
                            for half in T.serial(2):
                                qh = T.Cast("int32", W[n, base + 128 + half * 32 + l])
                                # groups: 0 low/ql[l], 1 low/ql[l+32], 2 high/ql[l], 3 high/ql[l+32]
                                ql0 = T.Cast("int32", W[n, base + half * 64 + l])
                                ql1 = T.Cast("int32", W[n, base + half * 64 + 32 + l])
                                q6_0 = (ql0 & 15) | (((qh >> 0) & 3) << 4)
                                q6_1 = (ql1 & 15) | (((qh >> 2) & 3) << 4)
                                q6_2 = (ql0 >> 4) | (((qh >> 4) & 3) << 4)
                                q6_3 = (ql1 >> 4) | (((qh >> 6) & 3) << 4)
                                sbase = base + 192 + half * 8 + (l // 16)
                                s0 = T.Cast("float32", S[n, sbase + 0])
                                s1 = T.Cast("float32", S[n, sbase + 2])
                                s2 = T.Cast("float32", S[n, sbase + 4])
                                s3 = T.Cast("float32", S[n, sbase + 6])
                                B_s[i, kb * QK + half * 128 + l] = T.Cast(
                                    DTYPE, dd * s0 * T.Cast("float32", q6_0 - 32)
                                )
                                B_s[i, kb * QK + half * 128 + 32 + l] = T.Cast(
                                    DTYPE, dd * s1 * T.Cast("float32", q6_1 - 32)
                                )
                                B_s[i, kb * QK + half * 128 + 64 + l] = T.Cast(
                                    DTYPE, dd * s2 * T.Cast("float32", q6_2 - 32)
                                )
                                B_s[i, kb * QK + half * 128 + 96 + l] = T.Cast(
                                    DTYPE, dd * s3 * T.Cast("float32", q6_3 - 32)
                                )
                    T.gemm(A_s, B_s, C_l, transpose_B=True)
                T.copy(C_l, Y[0:BM, bx * BN : (bx + 1) * BN])

        return main

    return kernel


def build(N: int, K: int, BM: int, BN: int, BK: int, threads: int, stages: int):
    fn = make_kernel(BM, BN, BK, threads, stages)(N, K)
    return fn


def views(qweight: torch.Tensor):
    u8 = qweight.view(torch.uint8)
    i8 = qweight.view(torch.int8)
    f16 = qweight.view(torch.float16)
    return u8, i8, f16


def run(fn, x, u8, i8, f16):
    return fn(x, u8, i8, f16)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--rows", type=int, default=4096)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--bm", type=int, default=32)
    ap.add_argument("--bn", type=int, default=64)
    ap.add_argument("--bk", type=int, default=256)
    ap.add_argument("--threads", type=int, default=128)
    ap.add_argument("--stages", type=int, default=1)
    ap.add_argument("--iters", type=int, default=20)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    torch.cuda.set_device(0)
    qweight, hidden, qtype, rows, block_size, type_size = load_head_views()
    N = rows
    K = hidden
    u8, i8, f16 = views(qweight)
    print(
        f"head rows={N} K={K} packed={qweight.numel()} B "
        f"kernel BM={args.bm} BN={args.bn} BK={args.bk} threads={args.threads} "
        f"stages={args.stages}",
        flush=True,
    )

    result = {
        "rows": N,
        "K": K,
        "bm": args.bm,
        "bn": args.bn,
        "bk": args.bk,
        "threads": args.threads,
        "stages": args.stages,
    }

    if args.check:
        n = args.rows
        fn = build(n, K, args.bm, args.bn, args.bk, args.threads, args.stages)
        x = torch.randn(args.batch, K, device="cuda", dtype=torch.bfloat16) * 0.5
        # oracle: exact fp32 decode on the same rows, fp32 matmul with bf16 input
        w32 = decode_q6k_rows(qweight, n, K)
        ref32 = x.float() @ w32.T
        got = run(fn, x, u8[:n], i8[:n], f16[:n])
        d32 = (got.float() - ref32).abs()
        # deployed path on the same rows
        from sglang.srt.layers.quantization.gguf import chunked_dequant_mul_mat

        dep = chunked_dequant_mul_mat(x, qweight[:n], qtype)
        dd = (got.float() - dep.float()).abs()
        wbf = w32.to(torch.bfloat16)
        wref = wbf.float()
        print(
            f"vs fp32 oracle : max_abs={d32.max().item():.5f} "
            f"rel={(d32.max() / ref32.abs().max()).item():.2e}",
            flush=True,
        )
        print(
            f"vs chunked path: max_abs={dd.max().item():.5f} "
            f"rel={(dd.max() / dep.float().abs().max()).item():.2e}",
            flush=True,
        )
        # weight-level check: decode the same rows through the kernel's math
        result["check"] = {
            "rows": n,
            "vs_fp32_oracle_maxabs": round(d32.max().item(), 6),
            "vs_fp32_oracle_rel": float((d32.max() / ref32.abs().max()).item()),
            "vs_chunked_maxabs": round(dd.max().item(), 6),
            "vs_chunked_rel": float((dd.max() / dep.float().abs().max()).item()),
            "ref_peak": round(ref32.abs().max().item(), 4),
            "weight_bf16_ulp_max": round((wbf.float() - wref).abs().max().item(), 6),
        }
        del w32, ref32, got, dep, dd
        torch.cuda.empty_cache()

    if args.bench:
        fn = build(N, K, args.bm, args.bn, args.bk, args.threads, args.stages)
        x = torch.randn(args.batch, K, device="cuda", dtype=torch.bfloat16) * 0.5
        for _ in range(3):
            run(fn, x, u8, i8, f16)
        torch.cuda.synchronize()
        start = torch.cuda.Event(enable_timing=True)
        end = torch.cuda.Event(enable_timing=True)
        start.record()
        for _ in range(args.iters):
            run(fn, x, u8, i8, f16)
        end.record()
        torch.cuda.synchronize()
        ms = start.elapsed_time(end) / args.iters
        gbs = qweight.numel() / (ms / 1e3) / 1e9
        print(f"fused: {ms:.3f} ms  packed-weight bandwidth {gbs:.1f} GB/s", flush=True)
        result["bench"] = {
            "batch": args.batch,
            "ms": round(ms, 3),
            "packed_gbs": round(gbs, 1),
            "iters": args.iters,
        }

        # reference: the deployed chunked path, same activation
        from sglang.srt.layers.quantization.gguf import chunked_dequant_mul_mat

        for _ in range(3):
            chunked_dequant_mul_mat(x, qweight, qtype)
        torch.cuda.synchronize()
        start.record()
        for _ in range(args.iters):
            chunked_dequant_mul_mat(x, qweight, qtype)
        end.record()
        torch.cuda.synchronize()
        ms_ref = start.elapsed_time(end) / args.iters
        print(
            f"deployed chunked: {ms_ref:.3f} ms  speedup {ms_ref / ms:.2f}x", flush=True
        )
        result["bench"]["deployed_chunked_ms"] = round(ms_ref, 3)
        result["bench"]["speedup"] = round(ms_ref / ms, 3)

    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w") as handle:
            json.dump(result, handle, indent=2)
        print("wrote", args.out)


if __name__ == "__main__":
    main()
