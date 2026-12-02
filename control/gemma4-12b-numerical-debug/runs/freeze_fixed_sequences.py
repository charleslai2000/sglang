#!/usr/bin/env python3
"""Freeze shared teacher-forced sequences from the matched BF16 llama.cpp run."""

import json
from pathlib import Path

R = Path("/data/sglang-hicache/gemma4-12b/runs/t0211")
inputs = json.load(open(R / "fixed-inputs.json"))
ref = json.load(open(R / "reference-bf16/logits.json"))
assert len(inputs["items"]) == len(ref["cases"]) == 16
out = {
    "source": "fixed-inputs.json plus the first 4 greedy continuation token IDs from reference-bf16/logits.json",
    "token_ids_are_identical_for_all_arms": True,
    "items": [],
}
for x, r in zip(inputs["items"], ref["cases"]):
    assert (x["subject"], x["doc_id"], x["question_id"]) == (
        r["subject"],
        r["doc_id"],
        r["question_id"],
    )
    assert r["response"]["tokens_evaluated"] == len(x["token_ids"])
    ids = x["token_ids"] + [int(t) for t in r["response"]["tokens"][:4]]
    assert len(ids) <= 4096
    out["items"].append(
        {
            "subject": x["subject"],
            "doc_id": x["doc_id"],
            "question_id": x["question_id"],
            "prompt_token_count": len(x["token_ids"]),
            "teacher_forced_suffix": r["response"]["tokens"][:4],
            "token_ids": ids,
        }
    )
(R / "fixed-sequences-4.json").write_text(json.dumps(out, indent=2) + "\n")
print(
    "frozen",
    len(out["items"]),
    "sequence length range",
    min(map(lambda x: len(x["token_ids"]), out["items"])),
    max(map(lambda x: len(x["token_ids"]), out["items"])),
)
