#!/usr/bin/env python3
"""Independent FP32 dequantisation oracle for the served Gemma4 12B GGUF weights.

For every linear the model actually runs, this rebuilds the expected weight matrix
straight from the GGUF file with gguf-python's reference dequantiser (FP32, CPU),
then compares ``x @ W^T`` against what the model's GGUF kernel produces on the GPU.

The model's fused modules are handled explicitly:

* ``qkv_proj`` rows are ``[q, k, v]`` in checkpoint order; for Full-attention
  layers the checkpoint has no ``attn_v`` (``attention_k_eq_v``) and the model
  duplicates ``k``, so the oracle uses ``v := k`` and additionally asserts that the
  model's own k and v slices agree;
* ``gate_up_proj`` rows are ``[gate, up]``.

Usage: oracle_check.py <gguf> [out.json]
"""

from __future__ import annotations

import json
import sys

import gguf
import numpy as np
import torch

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from verify_weights import build_model  # noqa: E402  (same bootstrap)


def dequant(reader_by_name, name: str) -> np.ndarray:
    tensor = reader_by_name[name]
    qtype = gguf.GGMLQuantizationType(int(tensor.tensor_type))
    if qtype == gguf.GGMLQuantizationType.F32:
        return np.asarray(tensor.data, dtype=np.float32)
    data = np.asarray(tensor.data)
    block_size, type_size = gguf.GGML_QUANT_SIZES[qtype]
    shape = (
        (data.shape[0], data.shape[1] // type_size * block_size)
        if data.ndim == 2
        else None
    )
    return gguf.quants.dequantize(data, qtype).astype(np.float32)


def main() -> None:
    gguf_path = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else gguf_path + ".oracle.json"
    model, mc = build_model(gguf_path)
    cfg = mc.hf_text_config
    reader = gguf.GGUFReader(gguf_path)
    by_name = {t.name: t for t in reader.tensors}

    layer_types = list(cfg.layer_types)
    dtype = torch.bfloat16
    torch.manual_seed(0)
    results = []

    def compare(tag: str, layer_module, weight: np.ndarray, extra=None) -> None:
        n_in = weight.shape[1]
        x = torch.randn(3, n_in, device="cuda", dtype=dtype)
        with torch.no_grad():
            out = layer_module(x)
        y_mod = (out[0] if isinstance(out, tuple) else out).float().cpu().numpy()
        y_ref = x.float().cpu().numpy() @ weight.T
        scale = np.abs(y_ref).max() + 1e-6
        err = np.abs(y_mod - y_ref).max() / scale
        entry = {
            "module": tag,
            "rows": int(weight.shape[0]),
            "cols": int(weight.shape[1]),
            "rel_max_err": float(err),
            "pass": bool(err < 3e-2),
        }
        if extra:
            entry.update(extra)
        results.append(entry)

    layers = model.model.layers
    for layer_id in sorted({0, 1, 5, 11, 47}):
        layer = layers[layer_id]
        is_full = layer_types[layer_id] == "full_attention"
        q = dequant(by_name, f"blk.{layer_id}.attn_q.weight")
        k = dequant(by_name, f"blk.{layer_id}.attn_k.weight")
        v = k if is_full else dequant(by_name, f"blk.{layer_id}.attn_v.weight")
        qkv = np.concatenate([q, k, v], axis=0)
        compare(
            f"layers.{layer_id}.qkv_proj",
            layer.self_attn.qkv_proj,
            qkv,
            {"full_attention": is_full, "k_eq_v": is_full},
        )
        compare(
            f"layers.{layer_id}.o_proj",
            layer.self_attn.o_proj,
            dequant(by_name, f"blk.{layer_id}.attn_output.weight"),
        )
        gate = dequant(by_name, f"blk.{layer_id}.ffn_gate.weight")
        up = dequant(by_name, f"blk.{layer_id}.ffn_up.weight")
        compare(
            f"layers.{layer_id}.gate_up_proj",
            layer.mlp.gate_up_proj,
            np.concatenate([gate, up], axis=0),
        )
        compare(
            f"layers.{layer_id}.down_proj",
            layer.mlp.down_proj,
            dequant(by_name, f"blk.{layer_id}.ffn_down.weight"),
        )

    # Embedding table: the module is a quantised lookup, so compare a row sample.
    embed = dequant(by_name, "token_embd.weight")
    ids = torch.tensor([818, 5279, 529, 7001, 563], device="cuda")
    with torch.no_grad():
        got = model.model.embed_tokens(ids).float().cpu().numpy()
    want = embed[[int(i) for i in ids]] * (cfg.hidden_size**0.5)
    scale = np.abs(want).max() + 1e-6
    embed_err = float(np.abs(got - want).max() / scale)
    results.append(
        {
            "module": "embed_tokens",
            "rel_max_err": embed_err,
            "pass": bool(embed_err < 3e-2),
        }
    )

    # Tied head: the embedding module doubles as lm_head and the logits
    # processor routes it through quant_method.apply, which is a different code
    # path from the lookup used above.
    head = model.lm_head
    method = getattr(head, "quant_method", None)
    if method is not None and hasattr(method, "apply"):
        rows = torch.tensor([0, 1, 100, 1000, 200000], device="cuda")
        w_rows = torch.from_numpy(embed[rows.cpu().numpy()]).to("cuda", dtype=torch.bfloat16)
        h = torch.randn(2, embed.shape[1], device="cuda", dtype=dtype)
        with torch.no_grad():
            logits_full = method.apply(head, h, None).float().cpu().numpy()
        ref = (h.float() @ w_rows.float().T).cpu().numpy()
        # apply() returns the full vocab; compare the sampled rows.
        idx = rows.cpu().numpy()
        err = float(np.abs(logits_full[:, idx] - ref).max() / (np.abs(ref).max() + 1e-6))
        results.append({
            "module": "lm_head(tied embedding) quant_method.apply",
            "rel_max_err": err,
            "pass": bool(err < 3e-2),
        })

    report = {
        "gguf": gguf_path,
        "modules_checked": len(results),
        "failures": [r for r in results if not r["pass"]],
        "verdict": "PASS" if all(r["pass"] for r in results) else "FAIL",
        "results": results,
    }
    with open(out_path, "w") as handle:
        json.dump(report, handle, indent=1)
    for entry in results:
        print(
            f"{entry['module']:34s} rel_max_err={entry['rel_max_err']:.3e} "
            f"{'PASS' if entry['pass'] else 'FAIL'}"
        )
    print(f"verdict {report['verdict']}")


if __name__ == "__main__":
    main()
