#!/usr/bin/env python3
import json
from pathlib import Path

R = Path("/data/sglang-hicache/gemma4-12b/runs/t0211/matrix")
files = ["c1-eager", "c32-eager", "c1-graph", "c32-graph"]
data = [json.load(open(R / f / "logits.json")) for f in files]
base = data[0]["cells"]
rows = []
for i, x in enumerate(base):
    r = {
        "subject": x["subject"],
        "doc_id": x["doc_id"],
        "question_id": x["question_id"],
        "cells": {},
    }
    for name, d in zip(files, data):
        y = d["cells"][i]
        assert (x["subject"], x["doc_id"], x["question_id"]) == (
            y["subject"],
            y["doc_id"],
            y["question_id"],
        )
        assert y["cached_tokens"] == 0
        r["cells"][name] = {
            "top1": int(y["top20"][0][1]),
            "top1_logprob": float(y["top20"][0][0]),
            "top20": y["top20"],
        }
    rows.append(r)
pairs = [("c1-eager", "c32-eager"), ("c1-eager", "c1-graph"), ("c1-eager", "c32-graph")]
summary = {
    "n": len(rows),
    "prompt_sequence": "fixed 4-token llama.cpp BF16 suffix",
    "pairwise": {},
    "rows": rows,
}
for a, b in pairs:
    matches = 0
    overlaps = []
    ds = []
    for r in rows:
        x = r["cells"][a]
        y = r["cells"][b]
        matches += x["top1"] == y["top1"]
        xm = {int(t[1]): float(t[0]) for t in x["top20"]}
        ym = {int(t[1]): float(t[0]) for t in y["top20"]}
        common = set(xm) & set(ym)
        overlaps.append(len(common))
        ds.extend(abs(xm[i] - ym[i]) for i in common)
    summary["pairwise"][a + " vs " + b] = {
        "top1_matches": matches,
        "mean_top20_overlap": sum(overlaps) / len(overlaps),
        "mean_abs_logprob_delta_common_top20": sum(ds) / len(ds),
        "max_abs_logprob_delta_common_top20": max(ds),
    }
(R / "matrix-comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps(summary["pairwise"], indent=2))
