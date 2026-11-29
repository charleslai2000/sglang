"""Exact FP32 linear for GGUF weights: the T018 correctness oracle.

The native GGUF kernel and Humming's W4A16 kernel are two *implementations*; to
say which one is wrong (and by how much) we need a third path that is not a
kernel at all: dequantise the checkpoint weight to FP32 exactly, then multiply in
FP32 with TF32 disabled. That is what this module provides, gated by
``SGLANG_GGUF_EXACT_LINEAR=1``.

The dequantisation used here is `ggml_dequantize` (the reference implementation);
its Q4_0 output was verified bitwise against an independent numpy decode and
against Humming's own payload in `runs/t018_value_audit.py` (10.9e9 values, 0
mismatches), so this path is an oracle for the served weights rather than a third
opinion about them.

Cost is fp32-GEMM speed (~2 TFLOP/s effective on this GPU) and one transient FP32
chunk of the weight, so it is for one-off qualification runs, never for serving.
"""

from __future__ import annotations

import os

import torch

_CHUNK_ROWS = int(os.environ.get("SGLANG_GGUF_EXACT_LINEAR_CHUNK", "4096"))


def enabled() -> bool:
    return bool(int(os.environ.get("SGLANG_GGUF_EXACT_LINEAR", "0")))


def _exact_mm(
    x2d: torch.Tensor, qweight: torch.Tensor, qweight_type: int
) -> torch.Tensor:
    import gguf

    from sglang.srt.layers.quantization.gguf import ggml_dequantize

    block_size, type_size = gguf.GGML_QUANT_SIZES[qweight_type]
    rows = qweight.shape[0]
    cols = qweight.shape[1] // type_size * block_size
    out = torch.empty((x2d.shape[0], rows), dtype=torch.float32, device=x2d.device)
    x32 = x2d.float()
    for start in range(0, rows, _CHUNK_ROWS):
        stop = min(start + _CHUNK_ROWS, rows)
        block = qweight[start:stop].contiguous()
        weight = ggml_dequantize(block, qweight_type, stop - start, cols, torch.float32)
        torch.matmul(x32, weight.t(), out=out[:, start:stop])
        del weight
    return out


def exact_linear(
    layer: torch.nn.Module, x: torch.Tensor, bias: torch.Tensor | None = None
) -> torch.Tensor:
    """``x @ W.T + b`` with W dequantised to FP32 and the GEMM done in FP32."""
    qweight = layer.qweight
    qweight_type = layer.qweight_type
    previous = torch.backends.cuda.matmul.allow_tf32
    torch.backends.cuda.matmul.allow_tf32 = False
    try:
        lead = x.shape[:-1]
        x2d = x.reshape(-1, x.shape[-1])
        shard_id = getattr(qweight, "shard_id", None)
        if shard_id:
            from sglang.srt.layers.quantization.gguf import _ordered_gguf_shard_ids

            pieces = []
            for idx in _ordered_gguf_shard_ids(shard_id):
                start, end, offset = qweight.shard_offset_map[idx]
                shard_type = qweight_type.shard_weight_type[idx]
                pieces.append(
                    _exact_mm(x2d, qweight[start:end, :offset].contiguous(), shard_type)
                )
            out = torch.cat(pieces, dim=1)
        else:
            out = _exact_mm(x2d, qweight, qweight_type.weight_type)
        if bias is not None:
            out = out + bias.float()
        return out.reshape(*lead, out.shape[-1]).to(x.dtype)
    finally:
        torch.backends.cuda.matmul.allow_tf32 = previous
