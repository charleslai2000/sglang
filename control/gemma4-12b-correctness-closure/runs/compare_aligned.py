#!/usr/bin/env python3
import json, sys
from pathlib import Path
import numpy as np

A = Path(sys.argv[1])
C = Path(sys.argv[2])
indices = tuple(int(x) for x in (sys.argv[4] if len(sys.argv) > 4 else "0,2,14").split(","))
out = []
for i in indices:
    a = np.load(A / f"parsed-{i}/final_logits.npy")
    c = np.load(C / f"full-logits.{i}.npy")
    d = c - a
    order_a = np.argsort(a)[-10:][::-1]
    order_c = np.argsort(c)[-10:][::-1]
    row = {
        "index": i,
        "argmax_a": int(a.argmax()),
        "argmax_c": int(c.argmax()),
        "same_argmax": int(a.argmax()) == int(c.argmax()),
        "top10_a": order_a.tolist(),
        "top10_c": order_c.tolist(),
        "top10_overlap": len(set(order_a) & set(order_c)),
        "cosine": float(a @ c / (np.linalg.norm(a) * np.linalg.norm(c))),
        "pearson": float(np.corrcoef(a, c)[0, 1]),
        "max_abs": float(np.max(np.abs(d))),
        "rmse": float(np.sqrt(np.mean(d * d))),
        "margin_a": float(np.sort(a)[-1] - np.sort(a)[-2]),
        "margin_c": float(np.sort(c)[-1] - np.sort(c)[-2]),
    }
    for t in range(48):
        aa = np.load(A / f"parsed-{i}/layer-{t:02d}.npy")
        cc = np.load(C / f"full-logits.{i}.layer_{t:02d}.npy")
        row.setdefault("layer_relative_l2", []).append(
            float(np.linalg.norm(cc - aa) / np.linalg.norm(aa))
        )
    row["largest_layer_relative_l2"] = int(np.argmax(row["layer_relative_l2"]))
    print(json.dumps(row, sort_keys=True), flush=True)
    out.append(row)
Path(sys.argv[3]).write_text(json.dumps(out, indent=2) + "\n")
