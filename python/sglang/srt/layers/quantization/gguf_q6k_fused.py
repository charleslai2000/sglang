"""Fused Q6_K dequant-GEMM for the tied LM head (TileLang, SM80/SM86).

The head is the checkpoint's token embedding: N rows of K=3840 weights, packed as
llama.cpp ``block_q6_K`` (210 bytes per 256 weights). The deployed path streams
those blocks through a dequantiser into a shared bf16 scratch and runs a cuBLAS
GEMM per 8,192-row chunk, which moves ~4.8 GB per decode step. This kernel reads
each packed block once, decodes it in registers/shared memory, and multiplies it
with the bf16 activations on tensor cores with fp32 accumulation, so the whole
step touches the packed weights only (~0.83 GB) and nothing expanded ever reaches
global memory.

Decode contract (identical to llama.cpp ``dequantize_row_q6_K``):

    value(j) = d * scales[half*8 + (l//16) + 2g] * (q6(j) - 32)
    q6(j)    = nibble(ql) | (qh >> 2g & 3) << 4
    half = j//128, g = (j%128)//32, l = j%32
    ql byte = half*64 + (32 if g in (1,3) else 0) + l, low nibble for g in (0,1)
    qh byte = half*32 + l

The two-level scale product is evaluated in fp32 and rounded to bf16 exactly where
the existing path rounds it, so results match the deployed head to within one
bf16 unit in the last place.

Toggle: ``SGLANG_GGUF_FUSED_Q6K_HEAD`` (default on). Any failure — no TileLang, no
SM80+, unusual shape — falls back to the chunked path, which stays compiled in.
"""

from __future__ import annotations

import functools
import logging
import os

import torch

from sglang.srt.utils import get_bool_env_var

logger = logging.getLogger(__name__)

Q6_K = 14
QK_K = 256
BLOCK_BYTES = 210
DTYPE = "bfloat16"

#: Shapes this kernel is built for. The head is the only GGUF linear with a
#: vocab-scale row count, and the eligible batch range is the decode band.
MIN_ROWS = 131072
MIN_M = 16
MAX_M = 64

#: Tile shape. BM covers the whole decode batch (M=32 at the production batch),
#: each CTA owns BN consecutive vocabulary rows, BK is one Q6_K block.
BM, BN, BK, THREADS, STAGES = 32, 64, 256, 128, 1

_DISABLED = False


def fused_q6k_head_enabled() -> bool:
    return get_bool_env_var("SGLANG_GGUF_FUSED_Q6K_HEAD", "true")


def _kernel_geometry():
    def read(name, default):
        raw = os.environ.get(name)
        if raw in (None, ""):
            return default
        try:
            return int(raw)
        except ValueError:
            return default

    return (
        read("SGLANG_GGUF_FUSED_Q6K_BM", BM),
        read("SGLANG_GGUF_FUSED_Q6K_BN", BN),
        read("SGLANG_GGUF_FUSED_Q6K_BK", BK),
        read("SGLANG_GGUF_FUSED_Q6K_THREADS", THREADS),
        read("SGLANG_GGUF_FUSED_Q6K_STAGES", STAGES),
    )


def fused_q6k_head_eligible(
    x: torch.Tensor, qweight: torch.Tensor, qweight_type: int
) -> bool:
    if _DISABLED or not fused_q6k_head_enabled():
        return False
    if not (x.is_cuda and qweight.is_cuda):
        return False
    if x.dtype != torch.bfloat16 or qweight.dtype != torch.uint8:
        return False
    if int(qweight_type) != int(Q6_K):
        return False
    if x.dim() != 2 or qweight.shape[0] < MIN_ROWS:
        return False
    if qweight.shape[1] % BLOCK_BYTES != 0:
        return False
    m = x.shape[0]
    if not (MIN_M <= m <= MAX_M):
        return False
    # One packed block per K-tile; K must be a whole number of them.
    return x.shape[1] % QK_K == 0


def _build_kernel(bm: int, bn: int, bk: int, threads: int, stages: int):
    """Compile (once) and return the TileLang kernel for a fixed M tile."""
    import tilelang
    import tilelang.language as T

    assert bk % QK_K == 0, "BK must be a multiple of the Q6_K block"
    kblocks = bk // QK_K

    @tilelang.jit(out_idx=[-1])
    def kernel(n: int, k: int):
        @T.prim_func
        def main(
            X: T.Tensor((bm, k), DTYPE),
            W: T.Tensor((n, k // QK_K * BLOCK_BYTES), "uint8"),
            S: T.Tensor((n, k // QK_K * BLOCK_BYTES), "int8"),
            D: T.Tensor((n, k // QK_K * BLOCK_BYTES // 2), "float16"),
            Y: T.Tensor((bm, n), DTYPE),
        ):
            with T.Kernel(T.ceildiv(n, bn), threads=threads) as bx:
                A_s = T.alloc_shared((bm, bk), DTYPE)
                B_s = T.alloc_shared((bn, bk), DTYPE)
                C_l = T.alloc_fragment((bm, bn), "float32")
                T.clear(C_l)
                for ko in T.Pipelined(k // bk, num_stages=stages):
                    T.copy(X[0:bm, ko * bk : (ko + 1) * bk], A_s)
                    for kb in T.serial(kblocks):
                        for i, l in T.Parallel(bn, 32):
                            base = (ko * kblocks + kb) * BLOCK_BYTES
                            row = bx * bn + i
                            dd = T.Cast("float32", D[row, base // 2 + 104])
                            for half in T.serial(2):
                                qh = T.Cast("int32", W[row, base + 128 + half * 32 + l])
                                ql0 = T.Cast("int32", W[row, base + half * 64 + l])
                                ql1 = T.Cast("int32", W[row, base + half * 64 + 32 + l])
                                sbase = base + 192 + half * 8 + (l // 16)
                                s0 = T.Cast("float32", S[row, sbase + 0])
                                s1 = T.Cast("float32", S[row, sbase + 2])
                                s2 = T.Cast("float32", S[row, sbase + 4])
                                s3 = T.Cast("float32", S[row, sbase + 6])
                                B_s[i, kb * QK_K + half * 128 + l] = T.Cast(
                                    DTYPE,
                                    dd
                                    * s0
                                    * T.Cast(
                                        "float32",
                                        ((ql0 & 15) | (((qh >> 0) & 3) << 4)) - 32,
                                    ),
                                )
                                B_s[i, kb * QK_K + half * 128 + 32 + l] = T.Cast(
                                    DTYPE,
                                    dd
                                    * s1
                                    * T.Cast(
                                        "float32",
                                        ((ql1 & 15) | (((qh >> 2) & 3) << 4)) - 32,
                                    ),
                                )
                                B_s[i, kb * QK_K + half * 128 + 64 + l] = T.Cast(
                                    DTYPE,
                                    dd
                                    * s2
                                    * T.Cast(
                                        "float32",
                                        ((ql0 >> 4) | (((qh >> 4) & 3) << 4)) - 32,
                                    ),
                                )
                                B_s[i, kb * QK_K + half * 128 + 96 + l] = T.Cast(
                                    DTYPE,
                                    dd
                                    * s3
                                    * T.Cast(
                                        "float32",
                                        ((ql1 >> 4) | (((qh >> 6) & 3) << 4)) - 32,
                                    ),
                                )
                    T.gemm(A_s, B_s, C_l, transpose_B=True)
                T.copy(C_l, Y[0:bm, bx * bn : (bx + 1) * bn])

        return main

    return kernel


@functools.lru_cache(maxsize=8)
def _get_kernel(bm: int, bn: int, bk: int, threads: int, stages: int, n: int, k: int):
    if not os.environ.get("TILELANG_CACHE_DIR"):
        cache = os.environ.get("SGLANG_CACHE_DIR")
        if cache:
            os.environ["TILELANG_CACHE_DIR"] = os.path.join(cache, "tilelang")
    return _build_kernel(bm, bn, bk, threads, stages)(n, k)


def fused_q6k_mul_mat(x: torch.Tensor, qweight: torch.Tensor, qweight_type: int):
    """Return logits for the tied Q6_K head, or None if the fused path is unavailable."""
    global _DISABLED
    if not fused_q6k_head_eligible(x, qweight, qweight_type):
        return None
    bm, bn, bk, threads, stages = _kernel_geometry()
    if x.shape[0] > bm:
        return None
    n = int(qweight.shape[0])
    k = int(x.shape[1])
    try:
        kernel = _get_kernel(bm, bn, bk, threads, stages, n, k)
        xin = x.contiguous()
        if xin.shape[0] < bm:
            # The tile is compiled for BM rows; pad and slice so one compiled
            # kernel serves every batch bucket the graph captures.
            pad = torch.zeros(bm - xin.shape[0], k, dtype=xin.dtype, device=xin.device)
            xin = torch.cat([xin, pad], dim=0)
            out = kernel(
                xin, qweight, qweight.view(torch.int8), qweight.view(torch.float16)
            )
            return out[: x.shape[0]]
        return kernel(
            xin, qweight, qweight.view(torch.int8), qweight.view(torch.float16)
        )
    except Exception as exc:  # pragma: no cover - depends on the local toolchain
        _DISABLED = True
        logger.warning(
            "fused Q6_K head disabled after failure (%r); falling back to the chunked "
            "dequant + bf16 GEMM path",
            exc,
        )
        return None
