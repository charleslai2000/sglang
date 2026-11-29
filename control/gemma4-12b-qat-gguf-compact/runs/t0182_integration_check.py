#!/usr/bin/env python3
"""T018.2: is the integrated chunked-LM-head dispatch actually taken and faster?

Loads the real Q6_K head from the checkpoint, reports the dispatch decision per
decode batch size, times the production entry point (`fused_mul_mat_gguf`) against
the MMQ kernel it replaces, and checks the result against an FP32 oracle.

Env: T0182_BATCHES (default 1,8,16,32), T0182_ITERS, T0182_OUT.
"""

from __future__ import annotations

import json
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q4_0_humming_equiv import GGUF, GGUFReader  # noqa: E402

OUT = os.environ.get(
    "T0182_INTEGRATION_OUT",
    "/data/sglang-hicache/gemma4-12b/runs/t0182-integration.json",
)
BATCHES = [int(x) for x in os.environ.get("T0182_BATCHES", "1,8,16,32").split(",")]
ITERS = int(os.environ.get("T0182_ITERS", "20"))
TENSOR = "token_embd.weight"


def timed(fn, iters=ITERS, warmup=3):
    for _ in range(warmup):
        fn()
    torch.cuda.synchronize()
    start = time.perf_counter()
    for _ in range(iters):
        fn()
    torch.cuda.synchronize()
    return (time.perf_counter() - start) / iters


def main() -> None:
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    from gguf import GGML_QUANT_SIZES

    from sglang.srt.layers.quantization.gguf import (
        chunked_dequant_mul_mat,
        chunked_lm_head_eligible,
        fused_mul_mat_gguf,
        ggml_dequantize,
        ggml_mul_mat_a8,
    )

    reader = GGUFReader(GGUF)
    dims, ggml_type, offset = reader.tensors[TENSOR]
    block_size, type_size = GGML_QUANT_SIZES[ggml_type]
    n_elems = int(np.prod(dims))
    reader.handle.seek(reader.data_start + offset)
    raw = np.frombuffer(
        reader.handle.read(n_elems // block_size * type_size), dtype=np.uint8
    )
    rows = int(dims[1])
    qweight = (
        torch.from_numpy(raw.copy())
        .view(torch.uint8)
        .cuda()
        .reshape(rows, -1)
        .contiguous()
    )
    hidden = qweight.shape[1] // type_size * block_size
    qtype = int(ggml_type)
    print(
        f"head: type={ggml_type} rows={rows} hidden={hidden} bytes={qweight.numel()} "
        f"dispatch(env={os.environ.get('SGLANG_GGUF_CHUNKED_LMHEAD', 'unset')})",
        flush=True,
    )
    result = {
        "qtype": qtype,
        "rows": rows,
        "hidden": hidden,
        "packed_bytes": int(qweight.numel()),
        "env_chunked": os.environ.get("SGLANG_GGUF_CHUNKED_LMHEAD", "unset"),
        "chunk_rows": int(os.environ.get("SGLANG_GGUF_CHUNKED_LMHEAD_CHUNK", 8192)),
        "batches": {},
    }

    for batch in BATCHES:
        x = torch.randn(batch, hidden, device="cuda", dtype=torch.bfloat16) * 0.5
        eligible = bool(chunked_lm_head_eligible(x, qweight, qtype))
        ms_prod = timed(lambda: fused_mul_mat_gguf(x, qweight, qtype))
        ms_chunk = timed(lambda: chunked_dequant_mul_mat(x, qweight, qtype))
        if eligible:
            ms_mmq = timed(lambda: ggml_mul_mat_a8(qweight, x, qtype, rows))
            base = ms_mmq
            speedup = ms_mmq / ms_prod
        else:
            ms_mmq = ms_prod
            base = ms_prod
            speedup = 1.0
        # eager-only reference for the graph path: no allocator reuse assumptions
        result["batches"][str(batch)] = {
            "eligible": eligible,
            "mmq_ms": round(ms_mmq * 1e3, 3),
            "chunked_ms": round(ms_chunk * 1e3, 3),
            "fused_prod_ms": round(ms_prod * 1e3, 3),
            "speedup_vs_mmq": round(speedup, 3),
        }
        print(
            f"b{batch:>2} eligible={eligible!s:5} mmq={ms_mmq * 1e3:7.3f} "
            f"chunked={ms_chunk * 1e3:7.3f} prod={ms_prod * 1e3:7.3f} "
            f"speedup={speedup:5.2f}x",
            flush=True,
        )
        del x
        torch.cuda.empty_cache()

    # FP32 oracle on a 4096-row slice: chunked numbers vs exact fp32 dequant+matmul.
    slice_rows = 4096
    x32 = torch.randn(32, hidden, device="cuda", dtype=torch.float32) * 0.5
    w32 = ggml_dequantize(
        qweight[:slice_rows], qtype, slice_rows, hidden, torch.float32
    )
    ref = x32 @ w32.T
    got = chunked_dequant_mul_mat(
        x32.to(torch.bfloat16), qweight[:slice_rows], qtype, chunk_rows=2048
    )
    mmq = ggml_mul_mat_a8(
        qweight[:slice_rows], x32.to(torch.bfloat16), qtype, slice_rows
    )
    result["oracle_slice"] = {
        "rows": slice_rows,
        "chunked_vs_fp32_maxabs": round((got.float() - ref).abs().max().item(), 6),
        "mmq_vs_fp32_maxabs": round((mmq.float() - ref).abs().max().item(), 6),
        "ref_peak": round(ref.abs().max().item(), 4),
        "chunked_vs_mmq_maxabs": round(
            (got.float() - mmq.float()).abs().max().item(), 6
        ),
    }
    print("oracle", result["oracle_slice"], flush=True)

    with open(OUT, "w") as handle:
        json.dump(result, handle, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
