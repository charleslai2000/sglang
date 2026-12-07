"""Opt-in FP32 exact-dequant GGUF linear oracle for qualification runs."""

from __future__ import annotations

import os

_CHUNK_ROWS = int(os.environ.get("SGLANG_GGUF_EXACT_LINEAR_CHUNK", "2048"))


def enabled() -> bool:
    return os.environ.get("SGLANG_GGUF_EXACT_LINEAR", "0") == "1"


def assert_not_capturing() -> None:
    """The CPU decoder/oracle cannot run inside a CUDA Graph capture."""
    import torch

    if torch.cuda.is_current_stream_capturing():
        raise RuntimeError(
            "SGLANG_GGUF_EXACT_LINEAR=1 is diagnostic-only and incompatible "
            "with CUDA Graph capture"
        )


def exact_linear(qweight, qtype, x):
    """Compute x @ independent GGUF dequant(qweight).T in FP32."""
    import gguf
    import torch

    block_size, type_size = gguf.GGML_QUANT_SIZES[qtype]
    rows = qweight.shape[0]
    cols = qweight.shape[1] // type_size * block_size
    x2d = x.reshape(-1, x.shape[-1]).float()
    output = torch.empty((x2d.shape[0], rows), dtype=torch.float32, device=x.device)
    old_tf32 = torch.backends.cuda.matmul.allow_tf32
    torch.backends.cuda.matmul.allow_tf32 = False
    try:
        for start in range(0, rows, _CHUNK_ROWS):
            end = min(start + _CHUNK_ROWS, rows)
            packed = qweight[start:end].detach().to("cpu").contiguous().numpy()
            weight = torch.from_numpy(gguf.quants.dequantize(packed, qtype)).to(
                device=x.device, dtype=torch.float32
            )
            torch.mm(x2d, weight.T, out=output[:, start:end])
            del weight
    finally:
        torch.backends.cuda.matmul.allow_tf32 = old_tf32
    return output.reshape(*x.shape[:-1], rows).to(x.dtype)
