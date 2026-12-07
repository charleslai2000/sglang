#!/usr/bin/env python3
"""Bounded direct oracle for the diagnostic SM86 GGUF AOT library."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import gguf
import torch

parser = argparse.ArgumentParser()
parser.add_argument("--library", required=True)
parser.add_argument("--output", required=True)
args = parser.parse_args()
lib = Path(args.library).resolve()
os.environ["SGLANG_KERNEL_COMMON_OPS_PATH"] = str(lib)

# Importing sgl_kernel initializes exactly the explicitly selected extension.
import sgl_kernel  # noqa: E402

loaded = Path(sgl_kernel.common_ops.__file__).resolve()
assert loaded == lib, (loaded, lib)
assert torch.cuda.get_device_capability() == (8, 6)

results = []
for qtype in (gguf.GGMLQuantizationType.Q4_0, gguf.GGMLQuantizationType.Q6_K):
    block_size, type_size = gguf.GGML_QUANT_SIZES[qtype]
    k = block_size * (1 if qtype == gguf.GGMLQuantizationType.Q6_K else 2)
    nrows = 3
    packed = torch.randint(
        0, 256, (nrows, k // block_size * type_size), dtype=torch.uint8
    )
    # Fix scale bytes to finite zero while retaining random quant payloads.
    if qtype == gguf.GGMLQuantizationType.Q4_0:
        packed[:, :2] = 0
    else:
        packed[:, 208:210] = 0
    reference = gguf.quants.dequantize(packed.numpy(), qtype)
    packed_cuda = packed.cuda()
    actual = (
        torch.ops.sgl_kernel.ggml_dequantize.default(
            packed_cuda, int(qtype), nrows, k, torch.float32
        )
        .cpu()
        .numpy()
    )
    max_abs = float(abs(reference - actual).max())
    if max_abs > 2e-4:
        raise AssertionError(f"{qtype.name}: max_abs={max_abs}")
    results.append(
        {"qtype": qtype.name, "shape": list(actual.shape), "max_abs": max_abs}
    )

payload = {
    "library": str(loaded),
    "sha256": hashlib.sha256(loaded.read_bytes()).hexdigest(),
    "torch": torch.__version__,
    "cuda_runtime": torch.version.cuda,
    "device": torch.cuda.get_device_name(),
    "capability": list(torch.cuda.get_device_capability()),
    "tests": results,
}
Path(args.output).write_text(json.dumps(payload, indent=2) + "\n")
print(json.dumps(payload, indent=2))
