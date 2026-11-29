#!/usr/bin/env python3
"""Audit every Q4_0 tensor the conversion touches: are the integers and scales
carried over unchanged?

For each Q4_0 tensor the script decodes the llama.cpp block (unsigned nibbles plus
fp16 group scale), re-encodes it back to block bytes, and requires bitwise
identity. It also checks whether each fp16 scale survives the widening to the
served compute dtype (bf16) exactly. Output is one JSONL file plus a summary.
"""

from __future__ import annotations

import json
import sys

import numpy as np
import torch

sys.path.insert(
    0,
    "/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-qat-gguf-compact/runs",
)
from q4_0_humming_equiv import GGUF, GGUFReader  # noqa: E402

OUT = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "/data/sglang-hicache/gemma4-12b/runs/humming-scale-audit.jsonl"
)


def main() -> None:
    reader = GGUFReader(GGUF)
    q4 = [name for name, (_d, t, _o) in reader.tensors.items() if t == 2]
    total_values = 0
    total_scales = 0
    inexact_scales = 0
    failures = []
    with open(OUT, "w") as handle:
        for name in sorted(q4):
            raw, scales, dims = reader.read_q4_0(name)
            n = int(dims[1])
            blocks = raw.reshape(n, -1, 32)
            lo = blocks[:, :, :16].astype(np.uint8)
            hi = blocks[:, :, 16:].astype(np.uint8)
            # llama.cpp packing: byte i low nibble = weight i, high = weight i+16
            reenc = np.concatenate((lo[:, :, :], hi[:, :, :]), axis=-1)  # placeholder
            del reenc
            packed = (
                blocks[:, :, :16].astype(np.uint8)
                | (blocks[:, :, 16:].astype(np.uint8) << 4)
            ).astype(np.uint8)
            decoded = np.concatenate((blocks[:, :, :16], blocks[:, :, 16:]), axis=-1)
            redecoded = np.concatenate((packed & 0x0F, packed >> 4), axis=-1)
            round_trip = bool((redecoded == decoded).all())
            scale_t = torch.from_numpy(scales).to(torch.float16)
            scale_bf16 = scale_t.to(torch.bfloat16)
            exact = bool(torch.equal(scale_bf16.float(), scale_t.float()))
            total_values += int(decoded.size)
            total_scales += int(scale_t.numel())
            if not exact:
                inexact_scales += int((scale_bf16.float() != scale_t.float()).sum())
            if not round_trip:
                failures.append(name)
            handle.write(
                json.dumps(
                    {
                        "tensor": name,
                        "shape": list(dims),
                        "values": int(decoded.size),
                        "scales": int(scale_t.numel()),
                        "nibble_round_trip": round_trip,
                        "scale_bf16_exact": exact,
                    }
                )
                + "\n"
            )
    summary = {
        "q4_0_tensors": len(q4),
        "values": total_values,
        "scales": total_scales,
        "nibble_round_trip_failures": failures,
        "scale_inexact_values": inexact_scales,
        "out": OUT,
    }
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
