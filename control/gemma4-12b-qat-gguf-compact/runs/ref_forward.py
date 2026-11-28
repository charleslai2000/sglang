#!/usr/bin/env python3
"""Single-token FP32 reference forward for the Gemma4 12B GGUF (CPU only).

With one token in context the attention softmax has a single element, so the whole
forward reduces to deterministic matrix math that can be computed independently of
SGLang on the CPU, streaming one dequantised layer at a time (peak ~1 GB of RAM).
It is the independent oracle for the served weights and for SGLang's logits.

The layer pattern mirrors transformers' ``Gemma4DecoderLayer``:

    resid  = x + post_attn_norm(attn(input_norm(x)))
    out    = (resid + post_ff_norm(mlp(pre_ff_norm(resid)))) * layer_scalar

Full-attention layers use ``v := k_proj`` (``attention_k_eq_v``) with separate
``k_norm``/``v_norm``, matching the checkpoint. RoPE is the identity for the first
token, which is why this oracle is restricted to a one-token prompt.

Usage: ref_forward.py <gguf> [token ids...]
"""

from __future__ import annotations

import sys

import gguf
import numpy as np

GGUF_PATH = sys.argv[1]
TOKENS = [int(t) for t in sys.argv[2:]] or [2]


def deq(by_name, name: str) -> np.ndarray:
    tensor = by_name[name]
    qtype = gguf.GGMLQuantizationType(int(tensor.tensor_type))
    if qtype == gguf.GGMLQuantizationType.F32:
        return np.asarray(tensor.data, dtype=np.float32)
    return gguf.quants.dequantize(np.asarray(tensor.data), qtype).astype(np.float32)


def rmsnorm(x: np.ndarray, w: np.ndarray | None, eps: float) -> np.ndarray:
    y = x * (1.0 / np.sqrt((x * x).mean(-1, keepdims=True) + eps))
    return y if w is None else y * w


def per_head_rmsnorm(x: np.ndarray, w: np.ndarray | None, eps: float) -> np.ndarray:
    return rmsnorm(x, w, eps) if w is not None else rmsnorm(x, None, eps)


def gelu_tanh(x: np.ndarray) -> np.ndarray:
    return 0.5 * x * (1.0 + np.tanh(np.sqrt(2.0 / np.pi) * (x + 0.044715 * x**3)))


def main() -> None:
    reader = gguf.GGUFReader(GGUF_PATH)
    by_name = {t.name: t for t in reader.tensors}
    meta = {k: f.contents() for k, f in reader.fields.items()}
    eps = float(meta["gemma4.attention.layer_norm_rms_epsilon"])
    n_layers = int(meta["gemma4.block_count"])
    hidden = int(meta["gemma4.embedding_length"])
    softcap = float(meta["gemma4.final_logit_softcapping"])

    embed = deq(by_name, "token_embd.weight")
    x = embed[TOKENS].copy() * np.sqrt(hidden)

    for layer in range(n_layers):
        p = f"blk.{layer}"
        has_v = f"{p}.attn_v.weight" in by_name
        scalar = float(deq(by_name, f"{p}.layer_output_scale.weight")[0])

        x_norm = rmsnorm(x, deq(by_name, f"{p}.attn_norm.weight"), eps)

        qw = deq(by_name, f"{p}.attn_q_norm.weight")
        kw = deq(by_name, f"{p}.attn_k_norm.weight")
        head_dim = qw.shape[0]
        assert kw.shape[0] == head_dim

        q_raw = x_norm @ deq(by_name, f"{p}.attn_q.weight").T
        k_raw = x_norm @ deq(by_name, f"{p}.attn_k.weight").T
        q_heads = q_raw.shape[1] // head_dim
        kv_heads = k_raw.shape[1] // head_dim

        q = q_raw.reshape(-1, q_heads, head_dim)
        q = q * (1.0 / np.sqrt((q * q).mean(-1, keepdims=True) + eps)) * qw
        k = k_raw.reshape(-1, kv_heads, head_dim)
        k = k * (1.0 / np.sqrt((k * k).mean(-1, keepdims=True) + eps)) * kw

        v_raw = k_raw if not has_v else x_norm @ deq(by_name, f"{p}.attn_v.weight").T
        v = v_raw.reshape(-1, kv_heads, head_dim)
        v = v * (1.0 / np.sqrt((v * v).mean(-1, keepdims=True) + eps))

        # Single token: softmax over one key is 1, so a query head's attention
        # output is its KV group's V head (GQA repeat, ratio q_heads/kv_heads).
        attn_heads = np.repeat(v, q_heads // kv_heads, axis=1)
        attn_out = (
            attn_heads.reshape(v.shape[0], -1)
            @ deq(by_name, f"{p}.attn_output.weight").T
        )

        resid = x + rmsnorm(
            attn_out, deq(by_name, f"{p}.post_attention_norm.weight"), eps
        )

        h = rmsnorm(resid, deq(by_name, f"{p}.ffn_norm.weight"), eps)
        gate = h @ deq(by_name, f"{p}.ffn_gate.weight").T
        up = h @ deq(by_name, f"{p}.ffn_up.weight").T
        mlp = (gelu_tanh(gate) * up) @ deq(by_name, f"{p}.ffn_down.weight").T

        x = (
            resid + rmsnorm(mlp, deq(by_name, f"{p}.post_ffw_norm.weight"), eps)
        ) * scalar
        print(
            f"layer {layer:2d} |x|={np.linalg.norm(x):9.3f} scalar={scalar:.5f} "
            f"full={not has_v} q_heads={q_heads} kv_heads={kv_heads} dim={head_dim}",
            flush=True,
        )

    final = rmsnorm(x, deq(by_name, "output_norm.weight"), eps)
    logits = final @ embed.T
    logits = softcap * np.tanh(logits / softcap)
    last = logits[-1]
    top = np.argsort(-last)[:8]
    print(
        "\nreference top-8 next tokens:",
        [(int(i), round(float(last[i]), 3)) for i in top],
    )
    print("reference argmax:", int(top[0]))


if __name__ == "__main__":
    main()
