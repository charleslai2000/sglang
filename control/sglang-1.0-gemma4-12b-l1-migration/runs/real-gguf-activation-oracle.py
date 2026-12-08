#!/usr/bin/env python3
"""Independent GGUF projection check on actual captured layer activations."""

import argparse, hashlib, json
from pathlib import Path
import gguf, numpy as np, torch

p = argparse.ArgumentParser()
p.add_argument("--tensor", required=True)
p.add_argument("--input", required=True)
p.add_argument("--v1-output", required=True)
p.add_argument("--output", required=True)
a = p.parse_args()
model = Path("/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf")
reader = gguf.GGUFReader(str(model))
t = next(t for t in reader.tensors if t.name == a.tensor)
print("dequant", t.name, t.tensor_type.name, t.shape, flush=True)
w = torch.from_numpy(
    np.asarray(
        gguf.quants.dequantize(np.array(t.data, copy=True), t.tensor_type),
        dtype=np.float32,
    )
)
x = torch.load(a.input, weights_only=True).float()[-1:].cpu().contiguous()
ref = x @ w.T
# Captured output is the complete post-layer residual boundary, not a raw projection.
y = torch.load(a.v1_output, weights_only=True).float()[-1:].cpu()
result = {
    "gguf_sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
    "tensor": t.name,
    "qtype": t.tensor_type.name,
    "shape": [int(v) for v in t.shape],
    "activation": a.input,
    "v1_post_layer_output": a.v1_output,
    "oracle": "gguf.quants.dequantize on CPU + CPU FP32 GEMM of the exact captured activation",
    "reference_shape": list(ref.shape),
    "captured_boundary_shape": list(y.shape),
    "raw_projection_comparison": "NOT APPLICABLE: captured layer boundary contains norm/attention/residual/MLP, not an isolated projection",
    "reference_norm": float(ref.norm()),
    "captured_boundary_norm": float(y.norm()),
}
Path(a.output).write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
