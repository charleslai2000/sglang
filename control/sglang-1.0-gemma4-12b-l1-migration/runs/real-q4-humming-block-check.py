#!/usr/bin/env python3
"""Compare Humming's transformed real GGUF Q4_0 block with GGML semantics."""

import json, os
import gguf
import torch
from humming import ops, dtypes
from humming.utils.weight import dequantize_weight
from sglang.srt.layers.quantization.gguf_humming import _decode

path = "/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf"
r = gguf.GGUFReader(path)
t = next(x for x in r.tensors if x.name == "blk.0.attn_q.weight")
raw = torch.from_numpy(t.data[:8].copy()).to("cuda", dtype=torch.uint8).reshape(1, -1)
values, scales = _decode(raw)
packed = ops.pack_weight(values.contiguous(), 4)
actual = dequantize_weight(packed, scales, None, None, dtypes.uint4, packed=True)
expected = (values.float() - 8) * scales.float().repeat_interleave(32, dim=-1)
print(
    json.dumps(
        {
            "tensor": t.name,
            "source_type": str(t.tensor_type),
            "shape": [int(x) for x in t.shape],
            "selected_rows": int(raw.shape[0]),
            "decoded_values": int(values.numel()),
            "max_abs_error": float((actual - expected).abs().max().item()),
            "all_equal": bool(torch.equal(actual, expected)),
            "scale_min": float(scales.min().item()),
            "scale_max": float(scales.max().item()),
        },
        indent=2,
    )
)
