#!/usr/bin/env python3
"""Operator-level probe: can a real GGUF Q4_0 tensor run through Humming with its
original fp16 group scales (no cast), and does it match the llama.cpp dequant?

The Q4_0 block is decoded to (unsigned 4-bit values, fp16 scale) exactly as
llama.cpp stores it. Humming is configured with ``b_dtype=uint4``,
``weight_scale_group_size=32``, ``bs_dtype=float16`` (the checkpoint's own scale
dtype) and ``a_dtype`` = the served compute dtype (bf16). ``already_padded=True``
is used because every 12B shape is already a multiple of the Humming padding
(256 on N, 128 on K); the script asserts that instead of assuming it.

Three arms for the same input:
  native  - SGLang's GGUF ``fused_mul_mat_gguf`` (the production path today)
  humming - the converted layer
  oracle  - fp32 ``x @ W.T`` with W = (q - 8) * d in float64
"""

from __future__ import annotations

import os
import sys

import torch

sys.path.insert(
    0,
    "/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-qat-gguf-compact/runs",
)
from q4_0_humming_equiv import GGUF, GGUFReader  # noqa: E402

from humming import dtypes, ops  # noqa: E402
from humming.config.enum import WeightScaleType  # noqa: E402
from humming.layer import HummingMethod  # noqa: E402
from humming.schema.humming import HummingWeightSchema  # noqa: E402

TENSORS = ["blk.0.attn_q.weight", "blk.5.attn_k.weight", "blk.0.ffn_down.weight"]


def decode(reader: GGUFReader, name: str):
    raw, scales, dims = reader.read_q4_0(name)
    n, k = int(dims[1]), int(dims[0])
    values = torch.from_numpy(raw.reshape(n, k)).to(torch.int32).cuda()
    scale = torch.from_numpy(scales.reshape(n, k // 32)).to(torch.float16).cuda()
    return values, scale, n, k


def build_humming_layer(values: torch.Tensor, scale: torch.Tensor, n: int, k: int,
                        keep_fp16_scale: bool = True):
    module = torch.nn.Module()
    packed = ops.pack_weight(values.contiguous(), 4)
    module.weight = torch.nn.Parameter(packed, requires_grad=False)
    module.weight_scale = torch.nn.Parameter(scale, requires_grad=False)
    schema = HummingWeightSchema(
        quant_method="humming",
        b_dtype=dtypes.uint4,
        bs_dtype={"fp16": dtypes.float16, "fp32": dtypes.float32, "bf16": dtypes.bfloat16}[
            os.environ.get("PROBE_SCALE", "fp16")
        ],
        weight_scale_group_size=32,
        weight_scale_type=WeightScaleType.GROUP,
        has_zero_point=False,
    )
    HummingMethod.prepare_layer_meta(
        layer=module,
        shape_n=n,
        shape_k=k,
        weight_schema=schema,
        input_schema=None,
        pad_n_to_multiple=256,
        pad_k_to_multiple=128,
        has_bias=False,
        torch_dtype=torch.float16 if os.environ.get("PROBE_ACT", "bf16") == "fp16" else torch.bfloat16,
    )
    meta = HummingMethod._get_meta(module, "")
    assert meta.pad_shape_n == 0 and meta.pad_shape_k == 0, (
        f"padding needed for {n}x{k}: n+{meta.pad_shape_n} k+{meta.pad_shape_k}"
    )
    HummingMethod.transform_humming_layer(module, already_padded=keep_fp16_scale)
    module.locks = torch.zeros(1024, dtype=torch.int32, device="cuda")
    return module


def main() -> None:
    reader = GGUFReader(GGUF)
    results = []
    for name in TENSORS:
        values, scale, n, k = decode(reader, name)
        scale16 = scale
        mode = os.environ.get("PROBE_SCALE", "fp16")   # fp16 | fp32 | bf16
        keep = mode != "bf16"
        act = torch.float16 if os.environ.get("PROBE_ACT", "bf16") == "fp16" else torch.bfloat16
        if mode == "bf16":
            scale = scale.to(torch.bfloat16)
        elif mode == "fp32":
            scale = scale.float()
        try:
            module = build_humming_layer(values, scale, n, k, keep)
        except Exception as exc:  # noqa: BLE001 - the probe is meant to report this
            print(
                f"{name}: CONVERT_FAILED {type(exc).__name__}: {str(exc)[:300]}",
                flush=True,
            )
            results.append(
                {"tensor": name, "converted": False, "error": str(exc)[:300]}
            )
            continue

        torch.manual_seed(0)
        x = torch.randn(4, k, device="cuda", dtype=torch.bfloat16) * 0.5
        # fp32 oracle: W = (q - 8) * d, exactly llama.cpp's rule.
        w = (values.to(torch.float64) - 8.0) * scale.to(
            torch.float64
        ).repeat_interleave(32, 1)
        oracle = x.to(torch.float64) @ w.T

        with torch.no_grad():
            out = HummingMethod.forward_layer(
                layer=module,
                inputs=x,
                compute_config={"use_f16_accum": False, "gemm_type": "dense"},
            )
        out = out.reshape(4, n).float()
        oracle = (x.to(torch.float64) @ w.T)

        from sglang.srt.layers.quantization.gguf import fused_mul_mat_gguf

        # Native arm: rebuild the llama.cpp block bytes from the same values.
        lo = values[:, 0::2].to(torch.uint8)  # placeholder, replaced below
        del lo
        qbytes = torch.zeros((n, k // 32 * 18), dtype=torch.uint8, device="cuda")
        blocks = qbytes.view(n, k // 32, 18)
        blocks[:, :, :2] = scale16.contiguous().view(torch.uint8).view(n, k // 32, 2)
        v16 = values.view(n, k // 32, 2, 16)
        blocks[:, :, 2:] = (v16[:, :, 0, :] | (v16[:, :, 1, :] << 4)).to(torch.uint8)
        native = fused_mul_mat_gguf(x_bf16, qbytes, 2)

        print("stats", {"out_mean": float(out.mean()), "out_std": float(out.std()),
                        "ref_mean": float(oracle.mean()), "ref_std": float(oracle.std())}, flush=True)
        rel_h = ((out.double() - oracle).abs().max() / oracle.abs().max()).item()
        rel_n = ((native.double() - oracle).abs().max() / oracle.abs().max()).item()
        rel_hn = (
            (out.double() - native.double()).abs().max() / native.abs().max()
        ).item()
        row = {
            "tensor": name,
            "converted": True,
            "shape": [n, k],
            "humming_vs_fp32_rel": rel_h,
            "native_vs_fp32_rel": rel_n,
            "humming_vs_native_rel": rel_hn,
        }
        results.append(row)
        print(row, flush=True)
        del module, values, scale, w, oracle, out, native, qbytes
        torch.cuda.empty_cache()

    ok = all(r.get("converted") and r["humming_vs_native_rel"] < 2e-2 for r in results)
    print("PROBE_OK" if ok else "PROBE_FAIL")


if __name__ == "__main__":
    main()
