#!/usr/bin/env python3
"""T020.2 — reference decoder for llama.cpp Q6_K, checked against the deployed kernel.

The fused kernel must produce the *same* values the current path produces, so before
writing any kernel this establishes the byte-level decode math on the real head
tensor: unpack a Q6_K block from raw bytes in torch, and compare with the deployed
`ggml_dequantize` (the same CUDA code the chunked path uses).

Q6_K block (llama.cpp `block_q6_K`, 210 bytes per 256 weights):
    ql[128]   low 4 bits      qh[64]  high 2 bits
    scales[16] int8, one per 16 weights      d  fp16 super-scale
value(j) = d * scales[half*8 + (l//16) + 2*g] * ( (nibble(l,g,half) | qh2<<4) - 32 )
  where half = j//128, g = (j%128)//32, l = j%32
"""

from __future__ import annotations

import os
import sys

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q4_0_humming_equiv import GGUF, GGUFReader  # noqa: E402

TENSOR = os.environ.get("T0202_TENSOR", "token_embd.weight")


def load_head_views():
    """Load the real head tensor and return zero-copy byte views of it."""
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
    q = torch.from_numpy(raw.copy()).view(torch.uint8).cuda().reshape(rows, -1)
    hidden = q.shape[1] // type_size * block_size
    return q, hidden, int(ggml_type), rows, block_size, type_size


def decode_q6k_rows(qweight: torch.Tensor, n_rows: int, hidden: int) -> torch.Tensor:
    """Float32 dequantisation of `n_rows` head rows, straight from the packed bytes."""
    blocks = hidden // 256
    w = qweight[:n_rows].reshape(n_rows, blocks, 210)
    ql = w[:, :, 0:128]
    qh = w[:, :, 128:192]
    sc = w[:, :, 192:208].view(torch.int8).to(torch.int32)
    d = w[:, :, 208:210].contiguous().view(torch.float16).to(torch.float32).squeeze(-1)

    out = torch.empty(n_rows, blocks, 256, dtype=torch.float32, device=qweight.device)
    for half in range(2):
        ql_h = ql[:, :, half * 64 : half * 64 + 64]
        qh_h = qh[:, :, half * 32 : half * 32 + 32]
        for g in range(4):
            # byte offset follows the *nibble half*: g in (1,3) reads ql[l+32],
            # g in (2,3) takes the high nibble. Mixing the two conditions is the
            # classic Q6_K decode error - it only shows up on some positions.
            off = 32 if g in (1, 3) else 0
            lo_byte = ql_h[:, :, off : off + 32]
            nib = (lo_byte & 0x0F) if g in (0, 1) else (lo_byte >> 4)
            hi = (qh_h >> (2 * g)) & 0x03
            q6 = (nib | (hi << 4)).to(torch.int32) - 32
            # scale index: half*8 + (l//16) + 2*g, l = 0..31
            idx = (torch.arange(32, device=qweight.device) // 16) + 2 * g + half * 8
            s = sc[:, :, idx].to(torch.float32)  # [rows, blocks, 32]
            val = d[:, :, None] * s * q6.to(torch.float32)
            out[:, :, half * 128 + g * 32 : half * 128 + g * 32 + 32] = val
    return out.reshape(n_rows, hidden)


def main() -> None:
    torch.cuda.set_device(0)
    qweight, hidden, qtype, rows, block_size, type_size = load_head_views()
    print(
        f"head: tensor={TENSOR} qtype={qtype} rows={rows} hidden={hidden} "
        f"packed_bytes={qweight.numel()} bytes/block={type_size} "
        f"weights/block={block_size} blocks/row={qweight.shape[1] // type_size}",
        flush=True,
    )

    n_check = 64
    mine = decode_q6k_rows(qweight, n_check, hidden)

    from sglang.srt.layers.quantization.gguf import ggml_dequantize

    deployed = ggml_dequantize(qweight[:n_check], qtype, n_check, hidden, torch.float32)
    diff = (mine - deployed).abs()
    print(
        f"decode check vs deployed fp32 dequant: max_abs={diff.max().item():.3e} "
        f"rel={diff.max().item() / deployed.abs().max().item():.3e} "
        f"bitwise_equal={(mine == deployed).all().item()}",
        flush=True,
    )

    # bf16 rounding must match the path the serving head uses.
    mine_bf16 = mine.to(torch.bfloat16)
    deployed_bf16 = ggml_dequantize(
        qweight[:n_check], qtype, n_check, hidden, torch.bfloat16
    )
    print(
        f"bf16 view: equal={(mine_bf16 == deployed_bf16).all().item()} "
        f"max_abs={(mine_bf16.float() - deployed_bf16.float()).abs().max().item():.3e}",
        flush=True,
    )
    assert (mine == deployed).all(), "reference decode does not match llama.cpp path"


if __name__ == "__main__":
    main()
