#!/usr/bin/env python3
"""Prove installed Humming uint4 packing and GGUF Q4_0 scale semantics."""

import json
import torch
from humming import ops, dtypes
from humming.utils.weight import dequantize_weight

# Exercise all nibble codes repeatedly: pack_weight requires K divisible by 32.
q = torch.tensor(([0, 1, 7, 8, 9, 15, 15, 0] * 4), device="cuda", dtype=torch.int32)[
    None, :
]
scale = torch.ones((1, 1), device="cuda", dtype=torch.float16)
results = {}
for label, encoded in (("raw_unsigned", q), ("centered_signed", q - 8)):
    packed = ops.pack_weight(encoded.contiguous(), 4)
    unpacked = ops.unpack_weight(packed, 4)
    decoded = dequantize_weight(packed, scale, None, None, dtypes.uint4, packed=True)
    results[label] = {
        "packed_int32": packed.cpu().tolist(),
        "unpacked": unpacked.cpu().tolist(),
        "schema_decoded": decoded.cpu().tolist(),
        "expected_q_minus_8": (q - 8).cpu().tolist(),
        "max_abs_error": float((decoded - (q - 8).float()).abs().max().item()),
    }
print(json.dumps(results, indent=2))
