#!/usr/bin/env python3
"""Summarise a GGUF checkpoint: metadata, tensor inventory, quant types, shapes.

Read-only. Emits a JSON file plus a compact human summary so the model geometry,
the tensor naming and the quantisation mix can be checked against the SGLang
Gemma4 implementation before anything is loaded on the GPU.

Usage: inspect_gguf.py <model.gguf> [out.json]
"""

from __future__ import annotations

import collections
import json
import sys

import gguf


def _field_value(reader, key):
    field = reader.fields.get(key)
    if field is None:
        return None
    try:
        value = field.contents()
    except Exception:
        return None
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            value = value.hex()[:32] + "..."
    if isinstance(value, list) and len(value) > 64:
        return f"<list len={len(value)}>"
    return value


def tensor_shape(reader, tensor):
    """Logical (ne0, ne1, ...) of a GGUF tensor, plus block layout for quantised ones."""
    return [int(n) for n in reversed(tensor.shape)]


def main() -> None:
    path = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else path + ".inventory.json"
    reader = gguf.GGUFReader(path)

    arch = reader.fields["general.architecture"].contents()
    meta = {}
    for key in sorted(reader.fields):
        if key.startswith("GGUF.") or key == "general.architecture":
            continue
        value = _field_value(reader, key)
        if value is None:
            continue
        if (
            key.startswith(arch + ".")
            or key.startswith("tokenizer.")
            or key == "general.name"
        ):
            if isinstance(value, (int, float, str)):
                meta[key] = value

    tensors = []
    type_names = collections.Counter()
    for tensor in reader.tensors:
        qtype = int(tensor.tensor_type)
        type_names[gguf.GGMLQuantizationType(qtype).name] += 1
        block = gguf.GGML_QUANT_SIZES.get(qtype)
        entry = {
            "name": tensor.name,
            "type": gguf.GGMLQuantizationType(qtype).name,
            "shape": tensor_shape(reader, tensor),
            "n_elements": int(tensor.n_elements),
            "n_bytes": int(tensor.n_bytes),
        }
        if block:
            entry["block_size"], entry["type_size"] = int(block[0]), int(block[1])
        tensors.append(entry)

    by_prefix = collections.Counter()
    for tensor in tensors:
        parts = tensor["name"].split(".")
        if parts[0] == "blk" and len(parts) > 1:
            by_prefix["blk.*." + ".".join(parts[2:])] += 1
        else:
            by_prefix[tensor["name"]] += 1

    inventory = {
        "path": path,
        "file_bytes": sum(t["n_bytes"] for t in tensors),
        "architecture": arch,
        "metadata": meta,
        "quant_types": dict(type_names),
        "tensor_name_patterns": dict(sorted(by_prefix.items())),
        "tensors": tensors,
    }
    with open(out_path, "w") as handle:
        json.dump(inventory, handle, indent=1)

    print(f"file            {path}")
    print(f"architecture    {arch}")
    print(f"tensor bytes    {inventory['file_bytes'] / 2**30:.2f} GiB")
    print(f"tensors         {len(tensors)}")
    print(
        "quant types     "
        + ", ".join(f"{k}={v}" for k, v in sorted(type_names.items()))
    )
    print("\nmetadata")
    for key, value in meta.items():
        text = str(value)
        print(f"  {key:52s} {text[:100]}")
    print("\ntensor name patterns (count)")
    for key, count in sorted(by_prefix.items()):
        print(f"  {key:52s} {count}")
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
