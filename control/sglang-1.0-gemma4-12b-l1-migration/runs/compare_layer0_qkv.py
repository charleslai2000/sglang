#!/usr/bin/env python3
"""Compare captured Layer-0 GGUF QKV payload/projection against source GGUF.

Large tensors stay in the external run directory. The report records paths and
SHA256 hashes only; raw files are never copied into Git.
"""

from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
import numpy as np
import torch
import gguf

SOURCE_NAMES = {
    "q": "blk.0.attn_q.weight",
    "k": "blk.0.attn_k.weight",
    "v": "blk.0.attn_v.weight",
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", required=True)
    ap.add_argument("--capture", required=True, type=Path)
    ap.add_argument("--report", required=True, type=Path)
    ap.add_argument("--source-only", action="store_true", help="Compare loaded shard bytes only; do not require a runtime projection capture.")
    args = ap.parse_args()
    packed_path = next(args.capture.glob("*-layer0-qkv-loaded-packed.pt"))
    meta_path = packed_path.with_suffix(".json")
    packed = torch.load(packed_path, map_location="cpu", weights_only=True).numpy()
    meta = json.loads(meta_path.read_text())
    reader = gguf.GGUFReader(args.gguf)
    tensors = {t.name: t for t in reader.tensors}
    spans = meta["shard_offset_map"]
    checks = {}
    for sid, source_name in SOURCE_NAMES.items():
        source = tensors[source_name]
        start, end, width = spans[sid]
        actual = np.ascontiguousarray(packed[start:end, :width])
        expected = np.ascontiguousarray(source.data)
        checks[sid] = {
            "source_name": source_name,
            "source_qtype": source.tensor_type.name,
            "source_shape": [int(v) for v in source.shape],
            "captured_shape": list(actual.shape),
            "source_sha256": hashlib.sha256(expected.view(np.uint8)).hexdigest(),
            "captured_sha256": hashlib.sha256(actual.view(np.uint8)).hexdigest(),
            "byte_equal": bool(
                actual.shape == expected.shape
                and actual.dtype == expected.dtype
                and np.array_equal(actual, expected)
            ),
            "captured_qtype": meta.get("shard_weight_types", meta.get("shard_types", {})).get(sid),
            "captured_span": [start, end, width],
        }
    projection = None
    capture_paths = [packed_path, meta_path]
    if not args.source_only:
        input_path = next(args.capture.glob("*-layer0-qkv-input.pt"))
        output_path = next(args.capture.glob("*-layer0-qkv-raw.pt"))
        capture_paths.extend((input_path, output_path))
        x = torch.load(input_path, map_location="cpu", weights_only=True).float().numpy()
        y = torch.load(output_path, map_location="cpu", weights_only=True).float().numpy()
    if not args.source_only:
        # Each shard is independently dequantized using the GGUF reference decoder;
        # concatenate in the same Q,K,V order as the SGLang packed weight.
        outputs = []
        for sid, source_name in SOURCE_NAMES.items():
            source = tensors[source_name]
            w = gguf.dequantize(source.data, source.tensor_type).reshape(
                source.shape[0], source.shape[1]
            )
            # GGUF reader shape is [in, out]; decoded bytes are [out, in].
            if w.shape[1] != x.shape[-1]:
                raise ValueError(
                    f"{sid}: decoded matrix {w.shape} incompatible with input {x.shape}"
                )
            outputs.append(x @ w.T)
        oracle = np.concatenate(outputs, axis=-1)
        diff = y - oracle
        projection = {
            "input_shape": list(x.shape), "actual_shape": list(y.shape),
            "oracle_shape": list(oracle.shape),
            "max_abs": float(np.max(np.abs(diff))),
            "mean_abs": float(np.mean(np.abs(diff))),
            "rmse": float(np.sqrt(np.mean(diff * diff))),
            "relative_l2": float(np.linalg.norm(diff) / max(np.linalg.norm(oracle), 1e-30)),
        }
    report = {
        "source_gguf": str(Path(args.gguf).resolve()),
        "source_gguf_sha256": sha(Path(args.gguf)),
        "capture_dir": str(args.capture.resolve()),
        "capture_files": {p.name: sha(p) for p in capture_paths},
        "shard_checks": checks,
        "projection": projection,
        "note": "Q/K/V rows are independently dequantized by gguf, projected in FP32 and concatenated in shard order.",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report_text = json.dumps(report, indent=2, sort_keys=True, default=int) + "\n"
    args.report.write_text(report_text)
    print(report_text)


if __name__ == "__main__":
    main()
