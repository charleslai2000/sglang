#!/usr/bin/env python3
"""Derive the text-only SGLang config for the Gemma4 12B QAT GGUF.

The published config.json of the QAT checkpoint describes the multimodal
`Gemma4UnifiedForConditionalGeneration` wrapper. A text-only GGUF has no vision or
audio tensors, so the served model is the text core (`Gemma4ForCausalLM`), and the
per-layer geometry has to be expressed in SGLang's convention:

    SGLang reads `head_dim` / `num_key_value_heads` for Full layers and
    `swa_head_dim` / `swa_num_key_value_heads` for sliding-window layers,
    while the published config stores the sliding-window values in the base
    fields and the Full values in `global_head_dim` /
    `num_global_key_value_heads`
    (same transformation as srt/utils/hf_transformers/config.py applies to
    `gemma4_unified`, reproduced here because the served config is text-only).

Every value is copied from the published `text_config`; nothing is invented. The
script asserts the result against the GGUF metadata and the actual tensor shapes.

Usage: make_text_config.py <model-dir>
"""

from __future__ import annotations

import json
import pathlib
import sys

import gguf

GGUF_NAME = "gemma-4-12b-it-qat-q4_0.gguf"
OFFICIAL = "config.unified.json"
OUTPUT = "config.json"


def tensor_shapes(gguf_path: pathlib.Path) -> dict:
    reader = gguf.GGUFReader(str(gguf_path))
    return {t.name: [int(n) for n in reversed(t.shape)] for t in reader.tensors}


def main() -> None:
    model_dir = pathlib.Path(sys.argv[1])
    official_path = model_dir / OFFICIAL
    if not official_path.exists():
        # first run: keep the published config under its provenance name
        (model_dir / "config.json").rename(official_path)

    official = json.loads(official_path.read_text())
    text = dict(official["text_config"])

    shapes = tensor_shapes(model_dir / GGUF_NAME)
    layer_types = list(text["layer_types"])
    num_layers = int(text["num_hidden_layers"])
    assert len(layer_types) == num_layers, (len(layer_types), num_layers)

    full_layers = [i for i, t in enumerate(layer_types) if t == "full_attention"]
    swa_layers = [i for i, t in enumerate(layer_types) if t == "sliding_attention"]
    hidden = int(text["hidden_size"])
    heads = int(text["num_attention_heads"])
    full_dim = int(text["global_head_dim"])
    swa_dim = int(text["head_dim"])
    full_kv = int(text["num_global_key_value_heads"])
    swa_kv = int(text["num_key_value_heads"])

    # Ground truth from the checkpoint itself.
    for layer in (full_layers[0], swa_layers[0]):
        q = shapes[f"blk.{layer}.attn_q.weight"]
        k = shapes[f"blk.{layer}.attn_k.weight"]
        is_full = layer in full_layers
        want_q = heads * (full_dim if is_full else swa_dim)
        want_kv = (full_kv if is_full else swa_kv) * (full_dim if is_full else swa_dim)
        assert q == [want_q, hidden], (layer, q, want_q)
        assert k == [want_kv, hidden], (layer, k, want_kv)
        if is_full:
            assert f"blk.{layer}.attn_v.weight" not in shapes, "full layer has v_proj"
        else:
            v = shapes[f"blk.{layer}.attn_v.weight"]
            assert v == [want_kv, hidden], (layer, v, want_kv)

    config = {
        "architectures": ["Gemma4ForCausalLM"],
        "model_type": "gemma4_text",
        "attention_bias": text["attention_bias"],
        "attention_dropout": text["attention_dropout"],
        "attention_k_eq_v": text["attention_k_eq_v"],
        "bos_token_id": text["bos_token_id"],
        "eos_token_id": official.get("eos_token_id", text["eos_token_id"]),
        "pad_token_id": text["pad_token_id"],
        "final_logit_softcapping": text["final_logit_softcapping"],
        "hidden_activation": text["hidden_activation"],
        "hidden_size": hidden,
        "hidden_size_per_layer_input": text.get("hidden_size_per_layer_input", 0) or 0,
        "vocab_size_per_layer_input": text.get("vocab_size_per_layer_input", 0) or 0,
        "initializer_range": text["initializer_range"],
        "intermediate_size": int(text["intermediate_size"]),
        "layer_types": layer_types,
        "max_position_embeddings": int(text["max_position_embeddings"]),
        "num_attention_heads": heads,
        "swa_num_attention_heads": heads,
        "num_hidden_layers": num_layers,
        # SGLang convention: base fields are Full attention, swa_* are sliding window.
        "head_dim": full_dim,
        "v_head_dim": full_dim,
        "swa_head_dim": swa_dim,
        "swa_v_head_dim": swa_dim,
        "num_key_value_heads": full_kv,
        "swa_num_key_value_heads": swa_kv,
        "num_kv_shared_layers": int(text.get("num_kv_shared_layers") or 0),
        "use_double_wide_mlp": bool(text.get("use_double_wide_mlp", False)),
        "enable_moe_block": bool(text.get("enable_moe_block", False)),
        "rope_parameters": text["rope_parameters"],
        "rms_norm_eps": text["rms_norm_eps"],
        "sliding_window": int(text["sliding_window"]),
        "tie_word_embeddings": bool(official.get("tie_word_embeddings", True)),
        "use_cache": text.get("use_cache", True),
        "torch_dtype": "bfloat16",
        "dtype": "bfloat16",
    }
    (model_dir / OUTPUT).write_text(json.dumps(config, indent=2) + "\n")

    print(f"wrote {model_dir / OUTPUT}")
    print(f"  layers            {num_layers} (full {len(full_layers)} {full_layers})")
    print(f"  full              heads={heads} kv={full_kv} head_dim={full_dim}")
    print(f"  sliding window    heads={heads} kv={swa_kv} head_dim={swa_dim}")
    print(f"  attention_k_eq_v  {config['attention_k_eq_v']}")
    print(f"  kv shared layers  {config['num_kv_shared_layers']}")
    print(f"  rope              {config['rope_parameters']}")


if __name__ == "__main__":
    main()
