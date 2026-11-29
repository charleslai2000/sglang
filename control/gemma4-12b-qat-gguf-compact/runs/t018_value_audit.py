#!/usr/bin/env python3
"""T018: are the *served* W4A16 weights numerically identical to the checkpoint?

T017 proved the nibbles and scales round-trip. This script closes the value level:

  * decode every Q4_0 tensor independently from the GGUF blocks,
  * build exactly what Humming stores (unsigned uint4 values + group-32 scale),
  * dequantise the Humming payload the way the kernel does (`q - 8`, then the
    group scale in the served dtype) and compare against the checkpoint's own
    fp32 dequantisation `(q - 8) * d` -- bitwise, value by value,
  * cross-check the independent decode against `gguf`'s reference dequantiser on
    a per-tensor row sample, so the oracle is not the same code twice.

Everything is CPU/numpy; no GPU and no model load.
"""

from __future__ import annotations

import json
import os
import sys

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q4_0_humming_equiv import GGUF, GGUFReader  # noqa: E402

OUT = os.environ.get(
    "T018_VALUE_AUDIT",
    "/data/sglang-hicache/gemma4-12b/runs/t018-value-audit.jsonl",
)
REFERENCE_ROWS = int(os.environ.get("T018_REFERENCE_ROWS", "64"))


def dequant(nibbles: np.ndarray, scale_f32: np.ndarray) -> np.ndarray:
    """(q - 8) * scale in fp32, per 32-value group."""
    signed = nibbles.astype(np.float32) - 8.0
    return signed * scale_f32.reshape(*scale_f32.shape, 1)


def main() -> None:
    from gguf import GGMLQuantizationType, quants

    reader = GGUFReader(GGUF)
    q4 = sorted(name for name, (_d, t, _o) in reader.tensors.items() if t == 2)
    totals = {
        "tensors": 0,
        "values": 0,
        "mismatched_values": 0,
        "reference_mismatches": 0,
        "max_abs_diff": 0.0,
        "scale_values": 0,
        "scale_bf16_inexact": 0,
    }
    rows = []
    for name in q4:
        nibbles, scales, dims = reader.read_q4_0(name)
        n_rows = int(dims[1]) if len(dims) == 2 else int(dims[0])
        per_row = nibbles.shape[0] // n_rows
        nib = nibbles.reshape(n_rows, per_row, 32)

        scale_f16 = torch.from_numpy(np.ascontiguousarray(scales))
        scale_bf16 = scale_f16.to(torch.bfloat16)
        scale_bf16_inexact = int((scale_bf16.float() != scale_f16.float()).sum())

        want = dequant(nib, scale_f16.float().numpy().reshape(n_rows, per_row))
        got = dequant(nib, scale_bf16.float().numpy().reshape(n_rows, per_row))

        diff = np.abs(got - want)
        max_abs = float(diff.max()) if diff.size else 0.0
        mismatched = int((got != want).sum())

        # Independent cross-check: re-read the exact bytes from the file and run
        # gguf's own reference dequantiser on the sampled rows.
        sample_rows = min(REFERENCE_ROWS, n_rows)
        dims_t, ggml_type, offset = reader.tensors[name]
        reader.handle.seek(reader.data_start + offset)
        blob = np.frombuffer(
            reader.handle.read(sample_rows * per_row * 18), dtype=np.uint8
        ).copy()
        ref_deq = quants.dequantize(
            blob.reshape(-1, 18), GGMLQuantizationType.Q4_0
        ).astype(np.float32)
        ref_bad = int(
            (ref_deq.reshape(sample_rows, -1) != want[:sample_rows].reshape(sample_rows, -1)).sum()
        )

        totals["tensors"] += 1
        totals["values"] += int(want.size)
        totals["mismatched_values"] += mismatched
        totals["max_abs_diff"] = max(totals["max_abs_diff"], max_abs)
        totals["scale_values"] += int(scale_f16.numel())
        totals["scale_bf16_inexact"] += scale_bf16_inexact
        totals["reference_mismatches"] += ref_bad
        rows.append(
            {
                "tensor": name,
                "shape": [int(x) for x in dims],
                "values": int(want.size),
                "mismatched_values": mismatched,
                "max_abs_diff": max_abs,
                "scale_bf16_inexact": scale_bf16_inexact,
                "reference_rows": sample_rows,
                "reference_mismatches": ref_bad,
            }
        )
        print(
            f"{name}: values={want.size} mismatched={mismatched} max_abs={max_abs:.3e} "
            f"scale_inexact={scale_bf16_inexact} ref_bad={ref_bad}",
            flush=True,
        )

    with open(OUT, "w") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    totals["verdict"] = (
        "PASS"
        if totals["mismatched_values"] == 0
        and totals["reference_mismatches"] == 0
        and totals["scale_bf16_inexact"] == 0
        else "FAIL"
    )
    totals["out"] = OUT
    print(json.dumps(totals, indent=1))


if __name__ == "__main__":
    main()
