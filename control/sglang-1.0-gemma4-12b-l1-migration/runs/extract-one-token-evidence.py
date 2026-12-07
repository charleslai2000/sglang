#!/usr/bin/env python3
"""Extract only the one-token service request snapshots, excluding health check."""

import json
from pathlib import Path

import numpy as np
import torch

run = Path(__file__).parent / "one-token-20261207T120043Z"
tensors = run / "runtime-tensors"
request_id = json.loads(next(tensors.glob("*-input-ids.json")).read_text())[
    "request_ranges"
][0][0]
# Probe snapshots are grouped sequentially by request; identify the exact ID
# record first, then constrain each tensor to the second 105-file capture group.
records = []
for metadata in sorted(tensors.glob("*-input-ids.json")):
    data = json.loads(metadata.read_text())
    rid = data["request_ranges"][0][0]
    if rid == "HEALTH_CHECK_6b4d71fe4ddd44b1a07b5b525d6a4426":
        continue
    request_id = rid
    index = int(metadata.name.split("-")[1])
    records.append((index, data))
if len(records) != 1:
    raise RuntimeError(f"expected exactly one non-health request, got {records}")
start, meta = records[0]
root = tensors


def load(index, name):
    path = root / f"c5d4952b-{index:06d}-{name}.pt"
    if not path.is_file():
        raise FileNotFoundError(path)
    return torch.load(path, map_location="cpu", weights_only=True)


ids = load(start, "input-ids")
positions = load(start + 1, "positions")
embedding = load(start + 2, "embedding-scaled")
assert ids.tolist() == [818, 5279, 529, 7001, 563], ids
assert positions.tolist() == [0, 1, 2, 3, 4], positions
assert embedding.shape == (5, 3840)
layer_inputs = [load(start + 3 + 2 * i, f"layer-{i:02d}-input") for i in range(48)]
layer_outputs = [load(start + 4 + 2 * i, f"layer-{i:02d}-output") for i in range(48)]
final_norm = load(start + 99, "final-norm")
logits = load(start + 100, "next-token-logits").float()
assert all(x.shape == (1, 3840) for x in layer_inputs + layer_outputs)
assert final_norm.shape == (1, 3840) and logits.shape == (1, 262144)
assert all(
    torch.isfinite(x).all()
    for x in [embedding, *layer_inputs, *layer_outputs, final_norm, logits]
)
argmax = int(logits.argmax(-1).item())
completion = json.loads((run / "completion.json").read_text())
assert completion["output_ids"] == [argmax]
np.savez_compressed(
    run / "target-request-tensors.npz",
    input_ids=ids.numpy(),
    positions=positions.numpy(),
    embedding_scaled=embedding.float().numpy(),
    final_norm=final_norm.float().numpy(),
    logits=logits.numpy(),
    **{f"layer_{i:02d}_input": layer_inputs[i].float().numpy() for i in range(48)},
    **{f"layer_{i:02d}_output": layer_outputs[i].float().numpy() for i in range(48)},
)
summary = {
    "request_id": request_id,
    "input_ids": ids.tolist(),
    "positions": positions.tolist(),
    "request_ranges": meta["request_ranges"],
    "layer_count": len(layer_outputs),
    "embedding_shape": list(embedding.shape),
    "layer_shapes": [list(x.shape) for x in layer_outputs],
    "final_norm_shape": list(final_norm.shape),
    "logits_shape": list(logits.shape),
    "argmax_id": argmax,
    "generated_token_ids": completion["output_ids"],
    "top10_ids": torch.topk(logits[0], 10).indices.tolist(),
    "top10_logits": torch.topk(logits[0], 10).values.tolist(),
    "logit_margin": float(torch.topk(logits[0], 2).values.diff().abs().item()),
    "health_check_excluded": True,
}
(run / "target-request-analysis.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary, indent=2))
