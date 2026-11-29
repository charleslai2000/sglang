#!/usr/bin/env python3
"""T018.2: can the tied Q6_K LM head beat `mul_mat_a8` with chunked dequant + cuBLAS?

The head is the checkpoint's token embedding, served packed (Q6_K) and tied to the
output projection: N=262,144 rows, K=3,840. The production kernel for the decode
batch is the GGUF MMQ path (`ggml_mul_mat_a8`). This script measures that against a
chunked "dequantize 8192 rows into a shared bf16 scratch, cuBLAS GEMM, write the
logits slice" pipeline, on the real tensor, and checks both against an fp32 oracle.

Environment:
  T0182_BATCHES  comma list, default 1,8,16,32
  T0182_CHUNK    dequant chunk in head rows, default 8192
  T0182_TENSOR   gguf tensor name, default token_embd.weight
  T0182_ITERS    timed iterations, default 20
  T0182_OUT      json output path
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
    "T0182_LM_HEAD_OUT", "/data/sglang-hicache/gemma4-12b/runs/t0182-lm-head.json"
)
BATCHES = [int(x) for x in os.environ.get("T0182_BATCHES", "1,8,16,32").split(",")]
CHUNK = int(os.environ.get("T0182_CHUNK", "8192"))
TENSOR = os.environ.get("T0182_TENSOR", "token_embd.weight")
ITERS = int(os.environ.get("T0182_ITERS", "20"))


def load_head():
    from gguf import GGML_QUANT_SIZES

    reader = GGUFReader(GGUF)
    dims, ggml_type, offset = reader.tensors[TENSOR]
    block_size, type_size = GGML_QUANT_SIZES[ggml_type]
    n_elems = int(np.prod(dims))
    reader.handle.seek(reader.data_start + offset)
    raw = np.frombuffer(
        reader.handle.read(n_elems // block_size * type_size), dtype=np.uint8
    )
    rows = int(dims[1]) if len(dims) == 2 else int(dims[0])
    qweight = torch.from_numpy(raw.copy()).view(torch.uint8).cuda()
    qweight = qweight.reshape(rows, -1).contiguous()
    hidden = qweight.shape[1] // type_size * block_size
    return qweight, hidden, int(ggml_type), rows


def chunked_head(
    x: torch.Tensor,
    qweight: torch.Tensor,
    qtype: int,
    chunk: int,
    hidden: int,
):
    """Dequantize `chunk` head rows into one shared bf16 scratch, GEMM, repeat."""
    from sglang.srt.layers.quantization.gguf import ggml_dequantize

    rows = qweight.shape[0]
    out = torch.empty((x.shape[0], rows), dtype=torch.bfloat16, device=x.device)
    scratch = None
    for start in range(0, rows, chunk):
        n = min(chunk, rows - start)
        w = ggml_dequantize(
            qweight[start : start + n], qtype, n, hidden, torch.bfloat16
        )
        if scratch is None:
            scratch = w
        else:
            scratch[:n].copy_(w)
        torch.mm(x, scratch[:n].T, out=out[:, start : start + n])
    return out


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
    import torch.cuda as tcuda

    from sglang.srt.layers.quantization.gguf import (
        dequantize_gguf_weight,
        fused_mul_mat_gguf,
        ggml_dequantize,
    )

    qweight, hidden, qtype, rows = load_head()
    print(
        f"head: tensor={TENSOR} qtype={qtype} rows={rows} hidden={hidden} "
        f"packed_bytes={qweight.numel()}",
        flush=True,
    )
    results = {
        "tensor": TENSOR,
        "qtype": qtype,
        "rows": rows,
        "hidden": hidden,
        "packed_bytes": int(qweight.numel()),
        "chunk": CHUNK,
        "batches": {},
    }

    for batch in BATCHES:
        x = torch.randn(batch, hidden, device="cuda", dtype=torch.bfloat16) * 0.5
        ref = fused_mul_mat_gguf(x, qweight, qtype)
        ms_ref = timed(lambda: fused_mul_mat_gguf(x, qweight, qtype))
        ms_chunk = timed(lambda: chunked_head(x, qweight, qtype, CHUNK, hidden))
        got = chunked_head(x, qweight, qtype, CHUNK, hidden)
        diff = (got.float() - ref.float()).abs()
        rel = diff.max().item() / max(ref.float().abs().max().item(), 1e-9)
        results["batches"][str(batch)] = {
            "mmq_ms": round(ms_ref * 1e3, 3),
            "chunked_ms": round(ms_chunk * 1e3, 3),
            "mmq_gbs": round(qweight.numel() / ms_ref / 1e9, 1),
            "chunked_gbs": round(qweight.numel() / ms_chunk / 1e9, 1),
            "max_abs_diff": round(diff.max().item(), 5),
            "rel_to_peak": round(rel, 6),
        }
        print(
            f"batch={batch:>2} mmq={ms_ref * 1e3:7.3f} ms chunked={ms_chunk * 1e3:7.3f} ms "
            f"speedup={ms_ref / ms_chunk:5.2f}x maxabs={diff.max().item():.5f} "
            f"rel={rel:.2e}",
            flush=True,
        )
        del x, ref, got
        torch.cuda.empty_cache()

    # fp32 oracle on a slice: does the chunked path agree with true dequantised math?
    x = torch.randn(8, hidden, device="cuda", dtype=torch.float32) * 0.5
    slice_rows = 256
    w32 = ggml_dequantize(qweight[:slice_rows], qtype, slice_rows, -1, torch.float32)
    ref32 = x @ w32.T
    got = chunked_head(
        x.to(torch.bfloat16), qweight[:slice_rows], qtype, CHUNK, hidden
    )
    mmq = fused_mul_mat_gguf(x.to(torch.bfloat16), qweight[:slice_rows], qtype)
    results["oracle_slice"] = {
        "rows": slice_rows,
        "chunked_vs_fp32_maxabs": round((got.float() - ref32).abs().max().item(), 5),
        "mmq_vs_fp32_maxabs": round((mmq.float() - ref32).abs().max().item(), 5),
        "ref_peak": round(ref32.abs().max().item(), 4),
    }
    print("oracle", results["oracle_slice"], flush=True)
    with open(OUT, "w") as handle:
        json.dump(results, handle, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
