#!/usr/bin/env python3
"""T018.1: Triton vs FlashInfer non-TC decode on the real Gemma4 12B SWA geometry.

Real geometry, taken from the checkpoint and the served configuration:
  q heads 16, kv heads 8 (GQA 2:1), head_dim 256 (qk and v), page_size 1,
  FP8 E5M2 KV, sliding window 1024, 40 SWA layers per step.

Both arms get the same physical page indices (page_size 1 means one page per
token), the same split budget and the same q/k/v buffers. Timings are CUDA-event
measurements of the kernel call only, and the script also reports the output
difference so the faster arm can be checked against the other one.
"""

from __future__ import annotations

import json
import os
import sys

import torch

OUT = os.environ.get(
    "T0181_OUT", "/data/sglang-hicache/gemma4-12b/runs/t0181-swa-decode.json"
)

Q_HEADS = 16
KV_HEADS = 8
HEAD_DIM = 256
PAGE = 1
WINDOW = 1024
POOL_TOKENS = 40993  # the served SWA pool size
LAYERS = 40
BATCHES = [int(x) for x in os.environ.get("T0181_BATCHES", "8,16,32").split(",")]
SPLITS = int(os.environ.get("T0181_SPLITS", "8"))
ITERS = int(os.environ.get("T0181_ITERS", "50"))
SCALE = 1.0 / (HEAD_DIM**0.5)


FIXED_LEN = int(os.environ.get("T0181_FIXED_LEN", "0"))


def build_inputs(batch: int, seed: int = 20261129):
    gen = torch.Generator(device="cpu").manual_seed(seed + batch)
    if FIXED_LEN:
        # Steady-state production shape: every request is at the window edge.
        lens = torch.full((batch,), min(FIXED_LEN, WINDOW), dtype=torch.int64)
    else:
        lens = torch.randint(1, WINDOW + 1, (batch,), generator=gen)
    # Request i occupies `lens[i]` distinct physical slots inside the pool, in
    # ring order like the SWA pool's window, so the indices are non-contiguous.
    sizes = lens.tolist()
    total = sum(sizes)
    slots = torch.randint(0, POOL_TOKENS, (total,), generator=gen)
    indptr = torch.zeros(batch + 1, dtype=torch.int32)
    indptr[1:] = torch.tensor(sizes, dtype=torch.int32).cumsum(0)
    return indptr, slots.to(torch.int32), lens.to(torch.int32)


def timed(fn, iters: int) -> float:
    for _ in range(5):
        fn()
    torch.cuda.synchronize()
    start = torch.cuda.Event(enable_timing=True)
    end = torch.cuda.Event(enable_timing=True)
    start.record()
    for _ in range(iters):
        fn()
    end.record()
    torch.cuda.synchronize()
    return start.elapsed_time(end) / iters


def main() -> None:
    from flashinfer import BatchDecodeWithPagedKVCacheWrapper

    from sglang.kernels.ops.attention.decode_attention import decode_attention_fwd

    torch.cuda.set_device(0)
    dev = torch.device("cuda")
    result = {
        "geometry": {
            "q_heads": Q_HEADS,
            "kv_heads": KV_HEADS,
            "head_dim": HEAD_DIM,
            "page_size": PAGE,
            "window": WINDOW,
            "pool_tokens": POOL_TOKENS,
            "layers": LAYERS,
            "kv_dtype": "float8_e5m2",
            "splits": SPLITS,
        },
        "fixed_kv_len": FIXED_LEN,
        "batches": {},
    }

    k_buf = torch.randn(
        POOL_TOKENS, KV_HEADS, HEAD_DIM, device=dev, dtype=torch.float32
    ).to(torch.float8_e5m2)
    v_buf = torch.randn(
        POOL_TOKENS, KV_HEADS, HEAD_DIM, device=dev, dtype=torch.float32
    ).to(torch.float8_e5m2)

    for batch in BATCHES:
        indptr, indices, lens = build_inputs(batch)
        indptr = indptr.to(dev)
        indices = indices.to(dev)
        lens = lens.to(dev)
        last_page_len = torch.ones(batch, dtype=torch.int32, device=dev)

        q = (
            torch.randn(batch, Q_HEADS, HEAD_DIM, device=dev, dtype=torch.bfloat16)
            * 0.5
        )
        o_triton = torch.empty(
            batch, Q_HEADS, HEAD_DIM, device=dev, dtype=torch.bfloat16
        )
        max_splits = SPLITS
        attn_logits = torch.empty(
            batch, Q_HEADS, max_splits, HEAD_DIM, device=dev, dtype=torch.float32
        )
        attn_lse = torch.empty(
            batch, Q_HEADS, max_splits, device=dev, dtype=torch.float32
        )
        num_kv_splits = torch.full((batch,), max_splits, dtype=torch.int32, device=dev)

        def run_triton():
            decode_attention_fwd(
                q,
                k_buf,
                v_buf,
                o_triton,
                indptr,
                indices,
                attn_logits,
                attn_lse,
                num_kv_splits,
                max_splits,
                SCALE,
                1.0,
                1.0,
                logit_cap=0.0,
                page_size=PAGE,
            )

        workspace = torch.zeros(128 * 1024 * 1024, dtype=torch.uint8, device=dev)
        wrapper = BatchDecodeWithPagedKVCacheWrapper(
            workspace, "NHD", use_tensor_cores=False
        )
        k_paged = k_buf.view(POOL_TOKENS, PAGE, KV_HEADS, HEAD_DIM)
        v_paged = v_buf.view(POOL_TOKENS, PAGE, KV_HEADS, HEAD_DIM)
        wrapper.plan(
            indptr,
            indices,
            last_page_len,
            Q_HEADS,
            KV_HEADS,
            HEAD_DIM,
            PAGE,
            q_data_type=torch.bfloat16,
            kv_data_type=torch.float8_e5m2,
            sm_scale=SCALE,
            window_left=-1,
        )

        def run_flashinfer():
            return wrapper.run(q, (k_paged, v_paged))

        o_fi = run_flashinfer()
        run_triton()
        torch.cuda.synchronize()

        diff = (o_fi.float() - o_triton.float()).abs()
        rel = (diff.max() / o_triton.float().abs().max().clamp_min(1e-6)).item()

        t_triton = timed(run_triton, ITERS)
        t_fi = timed(run_flashinfer, ITERS)
        # The backend does no per-layer plan, only one plan per step: include a
        # planning call amortised over the 40 layers for the FlashInfer arm.
        t_plan = timed(
            lambda: wrapper.plan(
                indptr,
                indices,
                last_page_len,
                Q_HEADS,
                KV_HEADS,
                HEAD_DIM,
                PAGE,
                q_data_type=torch.bfloat16,
                kv_data_type=torch.float8_e5m2,
                sm_scale=SCALE,
                window_left=-1,
            ),
            max(5, ITERS // 5),
        )
        step_triton = t_triton * LAYERS
        step_fi = t_fi * LAYERS + t_plan
        result["batches"][str(batch)] = {
            "kv_len_mean": float(lens.float().mean()),
            "kv_len_max": int(lens.max()),
            "triton_ms_per_layer": round(t_triton, 4),
            "flashinfer_ms_per_layer": round(t_fi, 4),
            "flashinfer_plan_ms": round(t_plan, 4),
            "triton_ms_per_step_40_layers": round(step_triton, 3),
            "flashinfer_ms_per_step_40_layers": round(step_fi, 3),
            "speedup": round(step_triton / step_fi, 3),
            "max_abs_diff": round(diff.max().item(), 6),
            "rel_to_max_output": round(rel, 6),
        }
        print(
            f"b{batch:<2} kv_len~{float(lens.float().mean()):6.1f} "
            f"triton {t_triton:7.4f} ms/layer  flashinfer {t_fi:7.4f} ms/layer "
            f"plan {t_plan:6.4f} ms  step40 {step_triton:7.3f} -> {step_fi:7.3f} ms "
            f"({step_triton / step_fi:5.2f}x)  maxdiff {diff.max().item():.3e}",
            flush=True,
        )

    with open(OUT, "w") as handle:
        json.dump(result, handle, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
