#!/usr/bin/env python3
"""Compare the full logits from the fixed short-prompt A/B/C runs."""

from __future__ import annotations

from pathlib import Path
import json
import torch
import torch.nn.functional as F

RUNS = {
    "A": Path(
        "/data/sglang-hicache/gemma4-12b/runs/controlled-A-20261208T091500Z/tensors/0e932c3e-000119-next-token-logits.pt"
    ),
    "B": Path(__file__).parent
    / "controlled-B-20261208T092003Z/tensors/e29c0e17-000119-next-token-logits.pt",
    "C": Path(
        "/data/sglang-hicache/gemma4-12b/runs/controlled-C-20261208T092000Z/tensors/6adb26f7-000120-next-token-logits.pt"
    ),
}


def load(path: Path) -> torch.Tensor:
    return torch.load(path, map_location="cpu", weights_only=True).float().reshape(-1)


def summary(x: torch.Tensor) -> dict:
    values, ids = torch.topk(x, 10)
    return {
        "argmax": int(ids[0]),
        "top10_ids": ids.tolist(),
        "top10_logits": values.tolist(),
        "top1_margin": float(values[0] - values[1]),
    }


def main() -> None:
    logits = {name: load(path) for name, path in RUNS.items() if path.is_file()}
    result = {
        name: {"path": str(RUNS[name]), **summary(x)} for name, x in logits.items()
    }
    base = logits["A"]
    for name, x in logits.items():
        if name == "A":
            continue
        delta = base - x
        result[name]["vs_A"] = {
            "max_abs": float(delta.abs().max()),
            "rmse": float(delta.square().mean().sqrt()),
            "relative_l2": float(delta.norm() / base.norm()),
            "cosine": float(F.cosine_similarity(base, x, dim=0)),
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
