#!/usr/bin/env python3
"""Verify one RID-bound Layer-0 QKV invocation against the source GGUF."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import gguf
import numpy as np
import torch

SOURCE_NAMES = {
    "q": "blk.0.attn_q.weight",
    "k": "blk.0.attn_k.weight",
    "v": "blk.0.attn_v.weight",
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def capture(root: Path, label: str, capture_id: str):
    matches = []
    for meta_path in root.glob(f"*-{label}.json"):
        metadata = json.loads(meta_path.read_text())
        if metadata.get("capture_id") == capture_id:
            tensor_path = meta_path.with_suffix(".pt")
            if not tensor_path.is_file():
                raise FileNotFoundError(tensor_path)
            matches.append((tensor_path, meta_path, metadata))
    if len(matches) != 1:
        raise ValueError(
            f"Expected exactly one {label} tensor for capture_id={capture_id}; found {len(matches)}"
        )
    return matches[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gguf", required=True, type=Path)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--capture-id", required=True)
    parser.add_argument("--rid", required=True)
    args = parser.parse_args()

    input_path, input_meta_path, input_meta = capture(
        args.capture, "layer0-qkv-normed-input", args.capture_id
    )
    output_path, output_meta_path, output_meta = capture(
        args.capture, "layer0-qkv-raw", args.capture_id
    )
    if input_meta != output_meta:
        raise ValueError(
            "Input/output metadata are not identical for the shared capture ID"
        )
    if input_meta.get("capture_id") != args.capture_id:
        raise ValueError("Capture ID mismatch")
    if input_meta.get("rids") != [args.rid]:
        raise ValueError(f"Unexpected capture RID set: {input_meta.get('rids')}")
    positions = input_meta.get("positions")
    if not isinstance(positions, list):
        raise ValueError(f"Expected captured positions list, got {type(positions).__name__}")
    x_tensor = torch.load(input_path, map_location="cpu", weights_only=True)
    y_tensor = torch.load(output_path, map_location="cpu", weights_only=True)
    if list(x_tensor.shape) != input_meta.get("input_shape"):
        raise ValueError("Input tensor shape does not match invocation metadata")
    if list(y_tensor.shape) != input_meta.get("raw_output_shape"):
        raise ValueError("Raw output shape does not match invocation metadata")
    if (
        x_tensor.ndim != 2
        or y_tensor.ndim != 2
        or x_tensor.shape[0] != y_tensor.shape[0]
    ):
        raise ValueError(
            f"Input/output rows do not align: {x_tensor.shape}, {y_tensor.shape}"
        )
    if len(positions) != x_tensor.shape[0]:
        raise ValueError(f"Position rows do not align: {len(positions)} positions for {x_tensor.shape[0]} tensor rows")
    x = x_tensor.float().numpy()
    actual = y_tensor.float().numpy()

    packed_paths = list(args.capture.glob("*-layer0-qkv-loaded-packed.pt"))
    if len(packed_paths) != 1:
        raise ValueError(
            f"Expected one post-load QKV weight tensor, found {len(packed_paths)}"
        )
    packed_path = packed_paths[0]
    packed = torch.load(packed_path, map_location="cpu", weights_only=True).numpy()
    packed_meta_path = packed_path.with_suffix(".json")
    packed_meta = json.loads(packed_meta_path.read_text())
    reader = gguf.GGUFReader(str(args.gguf))
    source_tensors = {tensor.name: tensor for tensor in reader.tensors}
    oracle_parts, shard_checks = [], {}
    for shard_id, source_name in SOURCE_NAMES.items():
        source = source_tensors[source_name]
        start, end, width = packed_meta["shard_offset_map"][shard_id]
        loaded = np.ascontiguousarray(packed[start:end, :width])
        source_bytes = np.ascontiguousarray(source.data)
        if (
            loaded.shape != source_bytes.shape
            or loaded.dtype != source_bytes.dtype
            or not np.array_equal(loaded, source_bytes)
        ):
            raise ValueError(
                f"Loaded {shard_id} bytes differ from source {source_name}"
            )
        captured_type = packed_meta.get("shard_types", {}).get(shard_id)
        if int(captured_type) != int(source.tensor_type):
            raise ValueError(
                f"{shard_id} qtype mismatch: {captured_type} != {source.tensor_type}"
            )
        # GGUF storage is [out, packed(in)]. The independent decoder preserves
        # row-major [out, in]; logical GGUF shape metadata is [in, out].
        weight = np.asarray(
            gguf.quants.dequantize(source_bytes, source.tensor_type), dtype=np.float32
        ).reshape(source_bytes.shape[0], -1)
        if weight.shape[1] != x.shape[1]:
            raise ValueError(
                f"{shard_id} decoded shape {weight.shape} incompatible with input {x.shape}"
            )
        oracle_parts.append(x @ weight.T)
        shard_checks[shard_id] = {
            "source_name": source_name,
            "source_type": source.tensor_type.name,
            "captured_type": int(captured_type),
            "logical_shape": [int(v) for v in source.shape],
            "storage_shape": list(source_bytes.shape),
            "loaded_span": [int(start), int(end), int(width)],
            "byte_equal": True,
            "sha256": hashlib.sha256(source_bytes.view(np.uint8)).hexdigest(),
        }
    oracle = np.concatenate(oracle_parts, axis=-1)
    if actual.shape != oracle.shape:
        raise ValueError(
            f"Projection shape mismatch: actual={actual.shape}, oracle={oracle.shape}"
        )
    diff = actual - oracle
    report = {
        "capture_id": args.capture_id,
        "rid": args.rid,
        "positions": {"count": len(positions), "first": positions[0], "last": positions[-1]},
        "forward_mode": input_meta["forward_mode"],
        "gguf": str(args.gguf.resolve()),
        "gguf_sha256": sha(args.gguf),
        "input_capture": {
            "file": input_path.name,
            "sha256": sha(input_path),
            "shape": list(x.shape),
        },
        "output_capture": {
            "file": output_path.name,
            "sha256": sha(output_path),
            "shape": list(actual.shape),
        },
        "packed_capture": {"file": packed_path.name, "sha256": sha(packed_path)},
        "shards": shard_checks,
        "projection": {
            "oracle_shape": list(oracle.shape),
            "max_abs": float(np.max(np.abs(diff))),
            "mean_abs": float(np.mean(np.abs(diff))),
            "rmse": float(np.sqrt(np.mean(diff * diff))),
            "relative_l2": float(
                np.linalg.norm(diff) / max(np.linalg.norm(oracle), 1e-30)
            ),
        },
        "oracle": "per-shard gguf.quants.dequantize + CPU FP32 GEMM; same invocation validated",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    args.report.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
