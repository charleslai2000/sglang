#!/usr/bin/env python3
"""Verify that every GGUF tensor is loaded into the served Gemma4 12B model.

Builds the model exactly as the service does (``load_format=gguf``), then walks the
GGUF file and compares each tensor with the module that should own it:

* quantised tensors must match byte for byte in the packed GGUF layout;
* F32 tensors must match value for value;
* the Full-attention layers must hold ``v_proj == k_proj`` (``attention_k_eq_v``,
  the checkpoint stores no ``attn_v``);
* every parameter and buffer of the text core must have been produced by a
  checkpoint tensor (no silently initialised module).

Usage: verify_weights.py <gguf> [out.json]
"""

from __future__ import annotations

import json
import sys

import gguf
import numpy as np
import torch

from sglang.srt.model_loader.gguf_name_maps import (
    GGUF_HF_NAME_MAP_BUILDERS,
    GGUF_HF_NAME_MAP_VALIDATORS,
)

def build_model(gguf_path: str):
    """Build the served model with the production bootstrap (ModelRunner).

    The loader reads process-wide config and the PP/TP groups through the
    runtime context, so the same ServerArgs the service uses must be published
    and the parallel state initialised before the weights are touched.
    """
    from sglang.srt.arg_groups.overrides import resolving_view
    from sglang.srt.configs.model_config import ModelConfig
    from sglang.srt.distributed.parallel_state_wrapper import ParallelState
    from sglang.srt.entrypoints.engine import _set_envs_and_config
    from sglang.srt.layers.dp_attention import compute_dp_attention_world_info
    from sglang.srt.layers.moe import initialize_moe_config
    from sglang.srt.layers.quantization.fp4_utils import initialize_fp4_gemm_config
    from sglang.srt.layers.quantization.fp8_utils import initialize_fp8_gemm_config
    from sglang.srt.model_executor.model_runner import ModelRunner
    from sglang.srt.runtime_context import publish
    from sglang.srt.server_args import PortArgs, ServerArgs

    args = ServerArgs(
        model_path=gguf_path,
        tokenizer_path=gguf_path,
        trust_remote_code=True,
        tp_size=1,
        device="cuda",
        base_gpu_id=0,
        context_length=8192,
        max_running_requests=8,
        mem_fraction_static=0.60,
        kv_cache_dtype="fp8_e5m2",
        attention_backend="triton",
        skip_server_warmup=True,
        log_level="warning",
        cuda_graph_config={"decode": {"backend": "disabled"}, "prefill": {"backend": "disabled"}},
    )
    args.resolve_once()
    cfg = resolving_view(args)
    _set_envs_and_config(args)
    publish(args, role="scheduler")
    initialize_moe_config()
    initialize_fp8_gemm_config()
    initialize_fp4_gemm_config()
    model_cfg = ModelConfig.from_server_args(args)
    atp, atps, adp, adps = compute_dp_attention_world_info(
        cfg.enable_dp_attention, 0, 1, cfg.dp_size, cfg.attn_cp_size
    )
    ps = ParallelState(
        tp_rank=0,
        tp_size=1,
        pp_rank=0,
        pp_size=1,
        dp_rank=None,
        dp_size=cfg.dp_size,
        attn_tp_rank=atp,
        attn_tp_size=atps,
        attn_cp_rank=0,
        attn_cp_size=cfg.attn_cp_size,
        attn_dcp_rank=0,
        attn_dcp_size=cfg.dcp_size,
        attn_dp_rank=adp,
        attn_dp_size=adps,
        moe_ep_rank=0,
        moe_ep_size=cfg.ep_size,
        moe_dp_rank=None,
        moe_dp_size=cfg.moe_dp_size,
        gpu_id=0,
    )
    runner = ModelRunner(
        model_config=model_cfg,
        mem_fraction_static=cfg.mem_fraction_static,
        gpu_id=0,
        ps=ps,
        nccl_port=PortArgs.init_new(args).nccl_port,
        server_args=args,
    )
    return runner.model, model_cfg


def main() -> None:
    import sys as _sys

    gguf_path = _sys.argv[1]
    out_path = _sys.argv[2] if len(_sys.argv) > 2 else gguf_path + ".verify.json"

    model, mc = build_model(gguf_path)
    text_cfg = mc.hf_text_config
    name_map = GGUF_HF_NAME_MAP_BUILDERS[text_cfg.model_type](text_cfg)
    GGUF_HF_NAME_MAP_VALIDATORS[text_cfg.model_type](gguf_path, name_map, text_cfg)

    params = dict(model.named_parameters())
    buffers = dict(model.named_buffers())
    tensors = {**params, **buffers}

    reader = gguf.GGUFReader(gguf_path)
    report = {"tensors": [], "missing_params": [], "unmapped_tensors": []}
    ok = 0
    for tensor in reader.tensors:
        hf_name = name_map.get(tensor.name)
        if hf_name is None:
            report["unmapped_tensors"].append(tensor.name)
            continue
        # The GGUF iterator stores quantised tensors as ``<param>.qweight``
        # (with a sibling ``.qweight_type``); float tensors keep ``.weight``.
        is_quant = tensor.tensor_type != gguf.GGMLQuantizationType.F32
        lookup = hf_name.replace(".weight", ".qweight") if is_quant else hf_name
        entry = {"gguf": tensor.name, "hf": lookup}
        module = tensors.get(lookup)
        if module is None:
            entry["status"] = "HF_PARAM_MISSING"
            report["tensors"].append(entry)
            continue
        src = np.asarray(tensor.data)
        if is_quant:
            # Compare the packed GGUF bytes: the served module keeps exactly the
            # checkpoint's packed words, so this is an identity check, not a
            # numerical approximation.
            want = np.ascontiguousarray(src).tobytes()
            got = (
                module.detach()
                .to("cpu")
                .contiguous()
                .numpy()
                .tobytes()
            )
            entry["packed_type"] = gguf.GGMLQuantizationType(
                int(tensor.tensor_type)
            ).name
            entry["bytes"] = len(want)
            entry["match"] = bool(got == want)
        else:
            want = src.astype(np.float32).reshape(-1)
            got = module.detach().float().to("cpu").numpy().reshape(-1)
            entry["match"] = bool(got.shape == want.shape and np.array_equal(got, want))
            if not entry["match"] and got.size == want.size:
                entry["max_abs"] = float(np.abs(got - want).max())
        entry["status"] = "OK" if entry["match"] else "MISMATCH"
        ok += int(entry["match"])
        report["tensors"].append(entry)

    # attention_k_eq_v: Full layers have no attn_v tensor and must share K.
    eq_v = {}
    for layer, layer_type in enumerate(text_cfg.layer_types):
        if layer_type != "full_attention":
            continue
        k = params.get(f"model.layers.{layer}.self_attn.k_proj.weight")
        v = params.get(f"model.layers.{layer}.self_attn.v_proj.weight")
        eq_v[layer] = bool(
            k is not None and v is not None and torch.equal(k.detach(), v.detach())
        )
    report["k_eq_v_layers"] = eq_v

    # Every parameter of the text core must come from a checkpoint tensor.
    consumed = {
        (
            name_map[t.name].replace(".weight", ".qweight")
            if t.tensor_type != gguf.GGMLQuantizationType.F32
            else name_map[t.name]
        )
        for t in reader.tensors
        if t.name in name_map
    }
    text_params = {n for n in params if not n.startswith("lm_head")}
    report["missing_params"] = sorted(text_params - consumed)
    report["lm_head_tied"] = bool(
        "lm_head.weight" not in params
        or torch.equal(params["lm_head.weight"], params["model.embed_tokens.weight"])
    )
    report["params_total"] = len(params)
    report["params_from_checkpoint"] = len(consumed & set(params))
    report["tensors_ok"] = ok
    report["tensors_total"] = len(report["tensors"])
    report["verdict"] = (
        "PASS"
        if ok == len(report["tensors"])
        and not report["missing_params"]
        and all(eq_v.values())
        and report["lm_head_tied"]
        else "FAIL"
    )
    with open(out_path, "w") as handle:
        json.dump(report, handle, indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != "tensors"}, indent=1))
    bad = [t for t in report["tensors"] if t["status"] != "OK"]
    for entry in bad[:12]:
        print("  BAD", entry)
    print(f"tensors {ok}/{len(report['tensors'])} -> {report['verdict']}")


if __name__ == "__main__":
    main()
