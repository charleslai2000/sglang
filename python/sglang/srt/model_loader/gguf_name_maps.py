# Copyright 2023-2026 SGLang Team
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# ==============================================================================
"""Per-architecture GGUF -> HF tensor name maps.

``GGUFModelLoader`` normally derives this map from ``gguf.get_tensor_name_map``,
which only covers architectures upstream gguf-py knows, and from a meta-device
``AutoModelForCausalLM.from_config`` to enumerate the HF parameter names. Neither
works for an architecture that lives outside transformers, so those are supplied
here instead.

A builder returns the complete ``{gguf_tensor_name: hf_param_name}`` map. Any
GGUF tensor left out of the map is skipped by ``gguf_quant_weights_iterator``,
which is how dummy tensors are dropped.
"""

from typing import Callable, Dict

from transformers import PretrainedConfig

# Sandwich naming: ffn_norm is the pre-FFN norm.
_MUSE_GLIMMER_LAYER_TENSORS = {
    "attn_norm": "input_layernorm",
    "post_attention_norm": "post_attn_norm",
    "ffn_norm": "post_attention_layernorm",
    "post_ffw_norm": "post_ffn_norm",
    "attn_q": "self_attn.q_proj",
    "attn_k": "self_attn.k_proj",
    "attn_v": "self_attn.v_proj",
    "attn_output": "self_attn.o_proj",
    "attn_gate": "self_attn.output_gate_proj",
    "ffn_gate": "mlp.gate_proj",
    "ffn_up": "mlp.up_proj",
    "ffn_down": "mlp.down_proj",
}

_MUSE_GLIMMER_GLOBAL_TENSORS = {
    "token_embd": "model.embed_tokens",
    "output_norm": "model.norm",
    "output": "lm_head",
}

# attn_q_norm/attn_k_norm omitted: Muse Glimmer's QK-norm is non-parametric.


def build_muse_glimmer_name_map(config: PretrainedConfig) -> Dict[str, str]:
    name_map = {
        f"{gguf}.weight": f"{hf}.weight"
        for gguf, hf in _MUSE_GLIMMER_GLOBAL_TENSORS.items()
    }
    for layer in range(config.num_hidden_layers):
        for gguf, hf in _MUSE_GLIMMER_LAYER_TENSORS.items():
            name_map[f"blk.{layer}.{gguf}.weight"] = f"model.layers.{layer}.{hf}.weight"
    return name_map


_GEMMA4_GLOBAL_TENSORS = {
    "token_embd.weight": "model.embed_tokens.weight",
    "output_norm.weight": "model.norm.weight",
    # Present only when the checkpoint does not tie the LM head.
    "output.weight": "lm_head.weight",
}

_GEMMA4_LAYER_TENSORS = {
    "attn_norm.weight": "input_layernorm.weight",
    "post_attention_norm.weight": "post_attention_layernorm.weight",
    "ffn_norm.weight": "pre_feedforward_layernorm.weight",
    "post_ffw_norm.weight": "post_feedforward_layernorm.weight",
    "attn_q.weight": "self_attn.q_proj.weight",
    "attn_k.weight": "self_attn.k_proj.weight",
    "attn_v.weight": "self_attn.v_proj.weight",
    "attn_output.weight": "self_attn.o_proj.weight",
    "attn_q_norm.weight": "self_attn.q_norm.weight",
    "attn_k_norm.weight": "self_attn.k_norm.weight",
    "ffn_gate.weight": "mlp.gate_proj.weight",
    "ffn_up.weight": "mlp.up_proj.weight",
    "ffn_down.weight": "mlp.down_proj.weight",
    "layer_output_scale.weight": "layer_scalar",
}

_GEMMA4_SKIPPED_TENSORS = {"rope_freqs.weight"}


def build_gemma4_name_map(config: PretrainedConfig) -> Dict[str, str]:
    """Build the GGUF-to-HF map for SGLang's Gemma4 text model.

    When the config declares ``attention_k_eq_v``, full-attention layers share
    K/V projection weights: their GGUF tensors omit V and the Gemma4 loader
    duplicates K into both fused-QKV shards. Sliding-window layers retain
    independent K and V.
    """
    layer_types = list(getattr(config, "layer_types", ()) or ())
    num_layers = int(config.num_hidden_layers)
    if len(layer_types) != num_layers:
        raise ValueError(
            f"Gemma4 GGUF mapping requires {num_layers} layer_types, got {len(layer_types)}"
        )
    name_map = dict(_GEMMA4_GLOBAL_TENSORS)
    for layer in range(num_layers):
        shared_kv = getattr(config, "attention_k_eq_v", False)
        full_attention = layer_types[layer] == "full_attention"
        for gguf_suffix, hf_suffix in _GEMMA4_LAYER_TENSORS.items():
            if gguf_suffix == "attn_v.weight" and shared_kv and full_attention:
                continue
            name_map[f"blk.{layer}.{gguf_suffix}"] = (
                f"model.layers.{layer}.{hf_suffix}"
            )
    return name_map


def validate_gemma4_gguf_coverage(
    gguf_path: str, name_map: Dict[str, str], config: PretrainedConfig
) -> None:
    """Reject target GGUF tensors without model consumers or required tensors."""
    import gguf

    reader = gguf.GGUFReader(gguf_path)
    tensor_names = {tensor.name for tensor in reader.tensors}
    skipped = tensor_names & _GEMMA4_SKIPPED_TENSORS
    if skipped - {"rope_freqs.weight"}:
        raise RuntimeError(f"Unexpected Gemma4 GGUF metadata tensors: {sorted(skipped)}")
    unmapped = tensor_names - set(name_map) - _GEMMA4_SKIPPED_TENSORS
    if unmapped:
        preview = ", ".join(repr(name) for name in sorted(unmapped)[:8])
        raise RuntimeError(
            f"Gemma4 GGUF has {len(unmapped)} tensors with no model consumer: {preview}"
        )
    allowed_absent = {"output.weight"} if config.tie_word_embeddings else set()
    missing = set(name_map) - tensor_names - allowed_absent
    if missing:
        preview = ", ".join(repr(name) for name in sorted(missing)[:8])
        raise RuntimeError(
            f"Gemma4 GGUF is missing {len(missing)} required tensors: {preview}"
        )


# Keyed by HF ``config.model_type`` (loader.py looks it up with that), which is
# distinct from GGUF ``general.architecture`` (``gemma4`` vs ``gemma4_text``).
GGUF_HF_NAME_MAP_BUILDERS: Dict[str, Callable[[PretrainedConfig], Dict[str, str]]] = {
    "gemma4_text": build_gemma4_name_map,
    "muse_glimmer": build_muse_glimmer_name_map,
}

GGUF_HF_NAME_MAP_VALIDATORS: Dict[
    str, Callable[[str, Dict[str, str], PretrainedConfig], None]
] = {"gemma4_text": validate_gemma4_gguf_coverage}
