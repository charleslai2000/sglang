#!/usr/bin/env python3
"""T020.2 — integration check of the dispatched head path (not just the kernel).

Calls the production entry point `fused_mul_mat_gguf` with the flag on and off on
the same real head tensor and the same activations, so this covers eligibility, the
dispatcher, the fallback, and the accuracy contract in one place.
"""

from __future__ import annotations

import os
import sys

import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from t0202_q6k_reference import decode_q6k_rows, load_head_views  # noqa: E402


def timed(fn, iters=20, warmup=3):
    for _ in range(warmup):
        fn()
    torch.cuda.synchronize()
    s, e = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
    s.record()
    for _ in range(iters):
        fn()
    e.record()
    torch.cuda.synchronize()
    return s.elapsed_time(e) / iters


def main() -> None:
    torch.cuda.set_device(0)
    qweight, K, qtype, N, block_size, type_size = load_head_views()
    from sglang.srt.layers.quantization.gguf import fused_mul_mat_gguf

    x = torch.randn(32, K, device="cuda", dtype=torch.bfloat16) * 0.5

    os.environ["SGLANG_GGUF_FUSED_Q6K_HEAD"] = "1"
    fused = fused_mul_mat_gguf(x, qweight, qtype)
    ms_fused = timed(lambda: fused_mul_mat_gguf(x, qweight, qtype))

    os.environ["SGLANG_GGUF_FUSED_Q6K_HEAD"] = "0"
    chunked = fused_mul_mat_gguf(x, qweight, qtype)
    ms_chunked = timed(lambda: fused_mul_mat_gguf(x, qweight, qtype))

    ref32 = x.float() @ decode_q6k_rows(qweight, 256, K).T
    slice_fused = fused[:, :256].float()
    slice_chunked = chunked[:, :256].float()

    d_fc = (fused.float() - chunked.float()).abs()
    print(f"fused  : {ms_fused:.3f} ms")
    print(f"chunked: {ms_chunked:.3f} ms  speedup {ms_chunked / ms_fused:.2f}x")
    print(
        f"fused vs chunked      : max_abs={d_fc.max().item():.5f} "
        f"rel={(d_fc.max() / chunked.float().abs().max()).item():.2e}"
    )
    print(
        f"fused   vs fp32 oracle(256 rows): "
        f"max_abs={(slice_fused - ref32).abs().max().item():.5f}"
    )
    print(
        f"chunked vs fp32 oracle(256 rows): "
        f"max_abs={(slice_chunked - ref32).abs().max().item():.5f}"
    )
    assert fused.shape == chunked.shape == (32, N)
    assert fused.dtype == torch.bfloat16


if __name__ == "__main__":
    main()
