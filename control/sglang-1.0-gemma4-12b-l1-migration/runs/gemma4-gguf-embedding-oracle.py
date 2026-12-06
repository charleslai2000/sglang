#!/usr/bin/env python3
"""Real-checkpoint Q6_K embedding/LM-head numerical oracle check."""

import argparse
import json
import numpy as np
import torch
import gguf
from transformers import AutoConfig

from sglang.srt.layers.quantization.gguf import GGUFConfig, GGUFEmbeddingMethod
from sglang.srt.models.gemma4_causal import Gemma4GGUFTextEmbedding
from sglang.srt.runtime_context import get_parallel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", default="/data/sglang-hicache/gemma4-12b/model")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--report", default="control/sglang-1.0-gemma4-12b-l1-migration/runs/gemma4-gguf-embedding-oracle-result.json")
    args = parser.parse_args()
    path = f"{args.model_dir}/gemma-4-12b-it-qat-q4_0.gguf"
    reader = gguf.GGUFReader(path)
    info = next(t for t in reader.tensors if t.name == "token_embd.weight")
    assert info.tensor_type == gguf.GGMLQuantizationType.Q6_K, info.tensor_type
    packed_np = np.array(info.data, copy=True)
    # GGUFReader exposes dimensions in GGML order; numpy data is row-major
    # [vocab rows, packed K bytes].
    logical_cols, rows = info.shape
    block_size, block_bytes = gguf.GGML_QUANT_SIZES[info.tensor_type]
    packed_cols = packed_np.shape[1]
    assert packed_cols * block_size // block_bytes == logical_cols
    assert (rows, logical_cols, packed_cols) == (262144, 3840, 3150)

    cfg = AutoConfig.from_pretrained(
        args.model_dir, trust_remote_code=True, local_files_only=True
    )
    module = Gemma4GGUFTextEmbedding(
        cfg.vocab_size,
        cfg.hidden_size,
        cfg.hidden_size**0.5,
        GGUFConfig(),
        prefix="model.embed_tokens",
    ).to(args.device)
    assert isinstance(module.quant_method, GGUFEmbeddingMethod)
    module.qweight.materialize(packed_np.shape, dtype=torch.uint8, device=args.device)
    module.qweight.data.copy_(torch.from_numpy(packed_np).to(args.device))
    module.qweight.tensor_shape = (rows, logical_cols)
    module.qweight_type.data.fill_(int(info.tensor_type))
    module.qweight_type.weight_type = int(info.tensor_type)
    module.quant_method.params_dtype = torch.bfloat16

    ids_np = np.array(
        [0, 1, 2, 42, 256, 1024, 4096, 8192, 16384, 32768, 65535, rows - 1],
        dtype=np.int64,
    )
    ids = torch.from_numpy(ids_np).to(args.device)
    with get_parallel().override(tp_group=None), torch.inference_mode():
        actual = module(ids)
    oracle = gguf.dequantize(packed_np[ids_np], info.tensor_type).reshape(
        len(ids_np), logical_cols
    )
    oracle_bf16 = torch.from_numpy(np.asarray(oracle, dtype=np.float32)).to(
        torch.bfloat16
    )
    expected_embed = (oracle_bf16 * cfg.hidden_size**0.5).to(torch.bfloat16)
    torch.testing.assert_close(actual.cpu(), expected_embed, rtol=0.01, atol=0.04)

    # GGUFLinearMethod.apply is the same projection dispatch used by the tied logits path.
    hidden = (
        torch.linspace(-1, 1, 3 * logical_cols, dtype=torch.float32)
        .reshape(3, logical_cols)
        .to(args.device, torch.bfloat16)
    )
    with torch.inference_mode():
        projected = module.quant_method.apply(module, hidden)
    # Compare selected rows using the independent CPU dequantizer, while production
    # fused_mul_mat_gguf calculates the full vocabulary projection.
    selected = np.asarray([0, 1, 42, 256, 4096, 65535, rows - 1], dtype=np.int64)
    selected_cpu = torch.from_numpy(
        np.asarray(
            gguf.dequantize(packed_np[selected], info.tensor_type), dtype=np.float32
        )
    )
    expected_selected = hidden.float().cpu() @ selected_cpu.T
    torch.testing.assert_close(
        projected[:, selected].float().cpu(), expected_selected, rtol=0.05, atol=0.12
    )
    assert projected.shape == (3, rows)

    report = {
        "tensor": info.name,
        "qtype": info.tensor_type.name,
        "packed_shape": list(packed_np.shape),
        "logical_shape": [int(rows), int(logical_cols)],
        "embedding_ids": [int(i) for i in ids_np.tolist()],
        "embedding_scale": cfg.hidden_size**0.5,
        "embedding_max_abs_error_vs_bf16_oracle": float(
            (actual.cpu() - expected_embed).abs().max()
        ),
        "lm_head_shape": [int(dim) for dim in projected.shape],
        "lm_head_selected_rows_max_abs_error": float(
            (projected[:, selected].float().cpu() - expected_selected).abs().max()
        ),
        "lm_head_storage_ptr": int(module.qweight.untyped_storage().data_ptr()),
        "embedding_storage_ptr": int(module.qweight.untyped_storage().data_ptr()),
        "output_scaling": "none; compared raw hidden @ dequantized tied rows",
    }
    serialized = json.dumps(report, indent=2)
    print(serialized)
    if args.report:
        with open(args.report, "w") as f:
            f.write(serialized + "\n")


if __name__ == "__main__":
    main()
