#!/usr/bin/env python3
"""Diagnostic-only Layer 0 QKV hook factory for SGLang forward_hooks.

The output directory must be on an external data filesystem. Only one bounded
request is captured. This hook observes the real qkv_proj invocation and does
not rerun or alter model math.
"""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path

import torch

_LOCK = threading.Lock()
_COUNTER = 0
_RUN = uuid.uuid4().hex[:8]


def _save(root: Path, label: str, value: torch.Tensor, metadata: dict) -> None:
    global _COUNTER
    if torch.cuda.is_current_stream_capturing():
        return
    with _LOCK:
        index = _COUNTER
        _COUNTER += 1
    stem = f"{_RUN}-{index:04d}-{label}"
    torch.save(value.detach().to("cpu").contiguous(), root / f"{stem}.pt")
    (root / f"{stem}.json").write_text(
        json.dumps(metadata, sort_keys=True, default=str) + "\n"
    )


def layer0_hook_factory(config: dict):
    root = Path(config["output_dir"])
    allowed = set(config["allowed_rids"])
    root.mkdir(parents=True, exist_ok=True)

    def hook(module, inputs, output):
        # hook_manager does not pass qualified module names; target the exact
        # configured QKV prefix after matching the model's module tree.
        if module.__class__.__name__ != "QKVParallelLinear":
            return
        if not hasattr(module, "qweight") or not hasattr(module, "qweight_type"):
            return
        if not hasattr(module, "input_size") or not hasattr(module, "output_sizes"):
            return
        request_file = root / "active-request.json"
        if not request_file.exists():
            return
        request = json.loads(request_file.read_text())
        if request.get("rid") not in allowed:
            return
        # QKVParallelLinear receives prefix `model.layers.0.self_attn.qkv_proj`.
        # Verify that exact target and exclude other GGUF linears.
        if str(getattr(module, "prefix", "")) != "model.layers.0.self_attn.qkv_proj":
            return
        x = inputs[0]
        y = output[0] if isinstance(output, tuple) else output
        common = {
            "rid": request["rid"],
            "module_prefix": str(getattr(module, "prefix", "")),
            "shape": list(x.shape),
            "dtype": str(x.dtype),
        }
        rid = request["rid"]
        # The one-token replay keeps the serving forward batch and model probe
        # unambiguous; reject any unexpected multi-row hook invocation.
        if x.ndim != 2 or y.ndim != 2 or x.shape[0] != 1 or y.shape[0] != 1:
            return
        _save(root, "layer0-qkv-input", x, {**common, "rid": rid})
        common.update(shape=list(y.shape), dtype=str(y.dtype), rid=rid)
        _save(root, "layer0-qkv-raw-output", y[-1:], common)
        weight = getattr(module, "qweight", None)
        if torch.is_tensor(weight) and weight.dtype == torch.uint8:
            qtype = module.qweight_type
            meta = {
                "rid": request["rid"],
                "module_prefix": str(getattr(module, "prefix", "")),
                "shape": list(weight.shape),
                "dtype": str(weight.dtype),
                "shards": list(getattr(weight, "shard_id", [])),
                "shard_offset_map": dict(getattr(weight, "shard_offset_map", {})),
                "shard_types": dict(getattr(qtype, "shard_weight_type", {})),
                "shard_weight_types": dict(getattr(qtype, "shard_weight_type", {})),
                "weight_type": int(getattr(qtype, "weight_type", 0)),
            }
            _save(root, "layer0-qkv-loaded-packed", weight, meta)

    return hook
