#!/usr/bin/env python3
"""Compare verified final-prefill-row v1 captures against archived T021.2 vectors."""

import json
from pathlib import Path
import numpy as np
import torch

BASE = Path("/data/sglang-hicache/gemma4-12b/runs/t0212")
ROOT = Path(__file__).parent
CAP = ROOT / "t0212-v1-rowfix-20261207T131151Z"
OUT = CAP / "same-history-layer-comparison.json"


def stats(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    d = a - b
    return {
        "rel_l2": float(np.linalg.norm(d) / np.linalg.norm(a)),
        "cosine_fp64": float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))),
        "max_abs": float(np.max(np.abs(d))),
    }


out = []
tensors = CAP / "runtime-tensors"
for idx in (0, 2, 14):
    mp = next(
        p
        for p in tensors.glob("*-input-ids.json")
        if f"m02-t0212-{idx}" in p.read_text()
    )
    stem = mp.name.split("-")[0]
    n = int(mp.name.split("-")[1])
    ids = torch.load(mp.with_suffix(".pt"), weights_only=True)
    pos = torch.load(tensors / f"{stem}-{n + 1:06d}-positions.pt", weights_only=True)
    assert int(pos[-1]) == len(ids) - 1 and len(ids) == len(
        (BASE / f"aligned-histories/history-{idx}.ids").read_text().split()
    )
    row = {
        "history_index": idx,
        "input_tokens": len(ids),
        "captured_final_position": int(pos[-1]),
        "layers": {},
    }
    for l in range(48):
        v = (
            torch.load(
                tensors / f"{stem}-{n + 4 + 2 * l:06d}-layer-{l:02d}-output.pt",
                weights_only=True,
            )
            .float()
            .numpy()[-1]
        )
        refs = {}
        for arm in ("b-stock-aligned-bf16-r1", "c-aligned-bf16-r1", "c-aligned-r7"):
            ref = np.load(BASE / arm / f"full-logits.{idx}.layer_{l:02d}.npy")
            refs[arm] = stats(ref, v)
        row["layers"][str(l)] = refs
    row["largest_rel_l2_layer_vs_B"] = max(
        range(48),
        key=lambda l: row["layers"][str(l)]["b-stock-aligned-bf16-r1"]["rel_l2"],
    )
    out.append(row)
    print(
        "history",
        idx,
        "final pos",
        int(pos[-1]),
        "largest-vs-B",
        row["largest_rel_l2_layer_vs_B"],
        "layer0",
        row["layers"]["0"]["b-stock-aligned-bf16-r1"],
        "layer47",
        row["layers"]["47"]["b-stock-aligned-bf16-r1"],
    )
OUT.write_text(json.dumps(out, indent=2) + "\n")
print(OUT)
