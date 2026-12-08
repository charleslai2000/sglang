#!/usr/bin/env python3
"""Summarize exact-history v1-vs-T021.2 logits and 48 layer boundaries."""

import json
from pathlib import Path
import numpy as np
import torch

BASE = Path("/data/sglang-hicache/gemma4-12b/runs/t0212")
ROOT = Path(__file__).parent
CAP = ROOT / "t0212-v1-20261207T123951Z"
OUT = CAP / "same-history-comparison.json"


def stats(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    d = a - b
    return {
        "rel_l2": float(np.linalg.norm(d) / max(np.linalg.norm(a), 1e-300)),
        "cosine_fp64": float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))),
        "max_abs": float(np.max(np.abs(d))),
    }


def main():
    result = []
    tensors = CAP / "runtime-tensors"
    cmeta = json.loads((BASE / "c-aligned-r7/full-logits.json").read_text())["cases"]
    casefile = {x["index"]: x for x in cmeta}
    # File indices are capture order: one warmup/probe precedes histories.
    c_logmap = {0: 2, 2: 3, 14: 4}
    b_logmap = {0: 2, 2: 3, 14: 4}
    for idx in (0, 2, 14):
        fixture = json.loads(
            (BASE / f"aligned-histories/history-{idx}.json").read_text()
        )
        expected = [
            int(x)
            for x in (BASE / f"aligned-histories/history-{idx}.ids").read_text().split()
        ]
        mp = next(
            p
            for p in tensors.glob("*-input-ids.json")
            if f"m02-t0212-{idx}" in p.read_text()
        )
        meta = json.loads(mp.read_text())
        stem = mp.name.split("-")[0]
        start = int(mp.name.split("-")[1])
        got = torch.load(mp.with_suffix(".pt"), weights_only=True).tolist()
        assert got == expected
        pos = torch.load(
            tensors / f"{stem}-{start + 1:06d}-positions.pt", weights_only=True
        ).tolist()
        assert pos == list(range(len(expected)))
        row = {
            "index": idx,
            "subject": fixture["subject"],
            "history_tokens": len(expected),
            "input_ids_exact": True,
            "positions_exact": True,
            "output_id": json.loads(
                (CAP / f"history-{idx}-completion.json").read_text()
            )["output_ids"][0],
            "old_c_argmax": casefile[idx]["argmax_id"],
            "old_b_argmax": int(
                json.loads((BASE / "b-stock-aligned-bf16-r1/full-logits.json").read_text())["cases"][
                    (0, 2, 14).index(idx)
                ]["argmax_id"]
            ),
            "old_c_logits_index": c_logmap[idx],
            "old_b_logits_index": b_logmap[idx],
        }
        oldlog = np.load(
            BASE / f"c-aligned-r7/sglang-logits/logits-{c_logmap[idx]:04d}.npy"
        ).reshape(-1)
        blog = np.load(
            BASE / f"b-stock-aligned-bf16-r1/sglang-logits/logits-{b_logmap[idx]:04d}.npy"
        ).reshape(-1)
        newlog = (
            torch.load(
                tensors / f"{stem}-{start + 100:06d}-next-token-logits.pt",
                weights_only=True,
            )
            .float()
            .numpy()
            .reshape(-1)
        )
        row["logits_vs_old_C"] = stats(oldlog, newlog)
        row["logits_vs_stock_B"] = stats(blog, newlog)
        row["logits_argmax"] = {
            "old": int(oldlog.argmax()),
            "v1": int(newlog.argmax()),
            "same": int(oldlog.argmax()) == int(newlog.argmax()),
        }
        row["layers"] = {}
        for layer in range(48):
            current = (
                torch.load(
                    tensors
                    / f"{stem}-{start + 4 + 2 * layer:06d}-layer-{layer:02d}-output.pt",
                    weights_only=True,
                )
                .float()
                .numpy()[-1]
            )
            arms = {}
            for arm in ("b-stock-aligned-bf16-r1", "c-aligned-bf16-r1", "c-aligned-r7"):
                ref = np.load(BASE / arm / f"full-logits.{idx}.layer_{layer:02d}.npy")
                arms[arm] = stats(ref, current)
            row["layers"][str(layer)] = arms
        row["largest_rel_l2_layer_vs_stock_B"] = max(
            range(48),
            key=lambda i: row["layers"][str(i)]["b-stock-aligned-bf16-r1"]["rel_l2"],
        )
        row["layer_0_to_12_rel_l2_vs_B"] = [
            row["layers"][str(i)]["b-stock-aligned-bf16-r1"]["rel_l2"]
            for i in range(13)
        ]
        row["interpretation"] = (
            "Historical B/C compute paths are references only; layer distance is not a correctness verdict. Current matched-path independent operator oracle is required before attributing a defect."
        )
        result.append(row)
    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print(OUT)
    for r in result:
        print(
            r["index"],
            r["subject"],
            "argmax",
            r["logits_argmax"],
            "old-C logits",
            r["logits_vs_old_C"],
            "largest relL2 layer vs B",
            r["largest_rel_l2_layer_vs_stock_B"],
        )


if __name__ == "__main__":
    main()
