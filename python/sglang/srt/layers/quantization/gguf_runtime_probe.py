"""Opt-in bounded runtime snapshots for Gemma4 GGUF qualification.

Enabled only when SGLANG_GGUF_RUNTIME_PROBE_DIR is set. The probe stores CPU
copies for one-process, serialized diagnostic runs; it is not a serving feature.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path

import torch

_lock = threading.Lock()
_counter = 0
_run_id = uuid.uuid4().hex[:8]


def enabled() -> bool:
    return bool(os.environ.get("SGLANG_GGUF_RUNTIME_PROBE_DIR"))


def request_allowed(request_ids) -> bool:
    """Reject readiness/synthetic forwards before writing diagnostic tensors."""
    if not enabled():
        return False
    if isinstance(request_ids, str):
        request_ids = [request_ids]
    allowlist = os.environ.get("SGLANG_GGUF_RUNTIME_PROBE_RIDS")
    if allowlist:
        allowed = set(allowlist.split(","))
        return bool(request_ids) and all(str(rid) in allowed for rid in request_ids)
    return bool(request_ids) and all(
        rid and not str(rid).startswith("HEALTH_CHECK_") for rid in request_ids
    )


def save_tensor(name: str, value: torch.Tensor, *, metadata=None) -> str:
    """Persist a detached CPU tensor and optional JSON metadata atomically."""
    if not enabled() or torch.cuda.is_current_stream_capturing():
        return ""
    global _counter
    root = Path(os.environ["SGLANG_GGUF_RUNTIME_PROBE_DIR"])
    root.mkdir(parents=True, exist_ok=True)
    with _lock:
        index = _counter
        _counter += 1
    stem = f"{_run_id}-{index:06d}-{name}"
    tensor_path = root / f"{stem}.pt"
    tmp_path = root / f".{stem}.tmp"
    torch.save(value.detach().to("cpu").contiguous(), tmp_path)
    os.replace(tmp_path, tensor_path)
    if metadata is not None:
        meta_path = root / f"{stem}.json"
        meta_tmp = root / f".{stem}.json.tmp"
        with meta_tmp.open("w") as stream:
            json.dump(metadata, stream, sort_keys=True, default=str)
            stream.write("\n")
        os.replace(meta_tmp, meta_path)
    if name in {"layer0-qkv-normed-input", "layer0-qkv-raw"} and metadata is not None:
        commit_path = root / f"{metadata['capture_id']}.ready"
        if name == "layer0-qkv-normed-input":
            present = root / f"{metadata['capture_id']}.input"
        else:
            present = root / f"{metadata['capture_id']}.output"
        present.touch()
        if (root / f"{metadata['capture_id']}.input").exists() and (
            root / f"{metadata['capture_id']}.output"
        ).exists():
            commit_path.touch()
    return str(tensor_path)
