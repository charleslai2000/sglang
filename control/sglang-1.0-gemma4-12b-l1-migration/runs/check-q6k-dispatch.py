#!/usr/bin/env python3
"""Compare real Q6_K tied-head dispatch for M=1/16/32 with independent GGUF rows."""

import json
import os
import sys

import gguf
import numpy as np
import torch

ROOT = "/home/ubuntu/workspaces/3rdparty/sglang-1.0"
MODEL = "/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf"


def main():
    reader = gguf.GGUFReader(MODEL)
    tensor = next(t for t in reader.tensors if t.name == "token_embd.weight")
    assert tensor.tensor_type == gguf.GGMLQuantizationType.Q6_K
    packed_np = np.array(tensor.data, copy=True)
    n, k = 262144, 3840
    assert packed_np.shape == (n, 3150)
    packed = torch.from_numpy(packed_np).to(device="cuda", dtype=torch.uint8)

    from sglang.srt.layers.quantization.gguf import fused_mul_mat_gguf
    from sglang.srt.layers.quantization import gguf_q6k_fused

    fused_q6k_head_eligible = gguf_q6k_fused.fused_q6k_head_eligible
    fused_calls = []
    original_fused = gguf_q6k_fused.fused_q6k_mul_mat

    def record_fused_call(*args, **kwargs):
        output = original_fused(*args, **kwargs)
        fused_calls.append(output is not None)
        return output

    gguf_q6k_fused.fused_q6k_mul_mat = record_fused_call

    # Independent checkpoint row oracle, chosen from the real GGUF bytes.
    selected = np.array([0, 42, 256, 4096, 65535, n - 1], dtype=np.int64)
    dequant = gguf.dequantize(packed_np[selected], tensor.tensor_type)
    w = torch.from_numpy(np.asarray(dequant, dtype=np.float32)).to("cuda")
    result = {"qtype": "Q6_K", "packed_shape": list(packed.shape), "rows": {}}
    for m in (1, 16, 32):
        torch.manual_seed(90210 + m)
        x = torch.randn(m, k, device="cuda", dtype=torch.bfloat16)
        expected = x.float() @ w.T
        eligible = fused_q6k_head_eligible(x, packed, tensor.tensor_type)
        fused_calls.clear()
        y = fused_mul_mat_gguf(x, packed, tensor.tensor_type)
        actual_fused = bool(fused_calls and fused_calls[-1])
        route = "native_mmvq" if m == 1 else ("fused_q6k" if actual_fused else "native_mmq_fallback")
        torch.cuda.synchronize()
        actual = y[:, selected].float()
        diff = (actual - expected).abs()
        row = {
            "fused_eligible": eligible,
            "actual_route": route,
            "fused_called": bool(fused_calls),
            "fused_succeeded": actual_fused,
            "output_shape": list(y.shape),
            "selected_rows": selected.tolist(),
            "max_abs_error_selected": float(diff.max().item()),
            "max_abs_reference": float(expected.abs().max().item()),
            "all_finite": bool(torch.isfinite(y).all().item()),
            "native_mmvq_expected": m == 1,
            "fused_candidate_expected": m in (16, 32),
        }
        assert row["all_finite"]
        assert row["output_shape"] == [m, n]
        assert row["max_abs_error_selected"] < 0.2, row
        if m == 1:
            assert not eligible and row["native_mmvq_expected"]
        else:
            assert eligible and row["fused_candidate_expected"]
        result["rows"][str(m)] = row
        print(json.dumps({"M": m, **row}), flush=True)
    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/q6k-dispatch-result.json"
    with open(out, "w") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(out)


if __name__ == "__main__":
    main()
