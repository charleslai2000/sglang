#!/usr/bin/env python3
"""Real GGUF Q4_0/Q6_K MMVQ/MMQ vs independent CPU dequant + FP32 GEMM.

Run only under the designated exclusive GPU lock. The operator path is loaded
from the explicitly selected SM86 common_ops binary.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path

import gguf
import numpy as np
import torch

p = argparse.ArgumentParser()
p.add_argument("--output", required=True)
p.add_argument("--library", required=True)
p.add_argument(
    "--gguf",
    default="/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf",
)
a = p.parse_args()
os.environ["SGLANG_KERNEL_COMMON_OPS_PATH"] = str(Path(a.library).resolve())
from sgl_kernel import ggml_mul_mat_a8, ggml_mul_mat_vec_a8, ggml_dequantize

lib_loaded = Path(__import__("sgl_kernel").common_ops.__file__).resolve()
assert lib_loaded == Path(a.library).resolve(), lib_loaded
assert torch.cuda.get_device_capability() == (8, 6)
reader = gguf.GGUFReader(a.gguf)
by_name = {t.name: t for t in reader.tensors}
selected = [
    "blk.0.attn_q.weight",
    "blk.0.ffn_gate.weight",
    "blk.0.ffn_up.weight",
    "blk.0.ffn_down.weight",
]
q6_name = "token_embd.weight"
results = []


def cpu_weight(t):
    raw = np.array(t.data, copy=True)
    return torch.from_numpy(
        np.asarray(gguf.quants.dequantize(raw, t.tensor_type), dtype=np.float32)
    )


def compare(name, t, batch, op, mode):
    w = cpu_weight(t)
    k = int(w.shape[1])
    rows = int(w.shape[0])
    # Fixed, nontrivial BF16 activation values; reference uses these exact values.
    g = torch.Generator(device="cpu").manual_seed(20261207 + batch + rows)
    xcpu = torch.randn((batch, k), generator=g, dtype=torch.float32).mul_(0.2)
    x = xcpu.to(torch.bfloat16).cuda()
    ref = x.float().cpu() @ w.T
    packed = torch.from_numpy(np.array(t.data, copy=True)).cuda().contiguous()
    if mode == "mmvq":
        got = ggml_mul_mat_vec_a8(packed, x, int(t.tensor_type), rows).float().cpu()
    else:
        got = ggml_mul_mat_a8(packed, x, int(t.tensor_type), rows).float().cpu()
    diff = (got - ref).abs()
    denom = ref.abs().clamp_min(0.05)
    result = {
        "tensor": name,
        "qtype": t.tensor_type.name,
        "batch": batch,
        "route": mode,
        "shape": [rows, k],
        "max_abs_error": float(diff.max()),
        "mean_abs_error": float(diff.mean()),
        "p99_abs_error": float(torch.quantile(diff.flatten(), 0.99)),
        "p99_relative_error_floor_0.05": float(
            torch.quantile(diff.flatten() / denom.flatten(), 0.99)
        ),
        "cosine": float(
            torch.nn.functional.cosine_similarity(got.flatten(), ref.flatten(), dim=0)
        ),
    }
    print(json.dumps(result), flush=True)
    results.append(result)
    del packed, got, ref, x, w
    torch.cuda.empty_cache()


# MMVQ is explicitly exercised for M=1/2; call it directly for M=2 despite
# the serving router's conservative batch threshold on wide matrices.
for name in selected:
    t = by_name[name]
    assert t.tensor_type == gguf.GGMLQuantizationType.Q4_0
    for batch in (1, 2):
        compare(name, t, batch, None, "mmvq")
# MMQ covers M=8/32 on all representative projection classes.
for name in selected:
    t = by_name[name]
    for batch in (8, 32):
        compare(name, t, batch, None, "mmq")
# Q6_K actual tied LM-head matrix multiply: M=1/2 exercises MMVQ, M=8/32 MMQ.
t = by_name[q6_name]
assert t.tensor_type == gguf.GGMLQuantizationType.Q6_K
for batch, route in ((1, "mmvq"), (2, "mmvq"), (8, "mmq"), (32, "mmq")):
    compare(q6_name, t, batch, None, route)

payload = {
    "gguf": a.gguf,
    "gguf_sha256": hashlib.sha256(Path(a.gguf).read_bytes()).hexdigest(),
    "library": str(lib_loaded),
    "library_sha256": hashlib.sha256(lib_loaded.read_bytes()).hexdigest(),
    "device": torch.cuda.get_device_name(),
    "capability": list(torch.cuda.get_device_capability()),
    "torch": torch.__version__,
    "cuda": torch.version.cuda,
    "oracle": "gguf.quants.dequantize on CPU + CPU FP32 GEMM; input BF16 values widened to FP32",
    "results": results,
}
Path(a.output).write_text(json.dumps(payload, indent=2) + "\n")
print("WROTE", a.output, flush=True)
