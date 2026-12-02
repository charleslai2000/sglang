#!/usr/bin/env python3
"""Select a deterministic, subject-stratified 16-item T021 MMLU-Pro probe."""

import glob
import hashlib
import json
from pathlib import Path

ROOT = Path("/data/sglang-hicache/gemma4-12b/runs/t021")
OUT = Path("/data/sglang-hicache/gemma4-12b/runs/t0211/selected-16.json")


def arm(name):
    rows = {}
    for path in glob.glob(
        str(ROOT / name / "lm-eval" / "**" / "samples_mmlu_pro_*.jsonl"), recursive=True
    ):
        subject = Path(path).name.split("samples_mmlu_pro_", 1)[1].split("_", 1)[0]
        for line in open(path):
            if not line.strip():
                continue
            row = json.loads(line)
            rows[(subject, row["doc_id"])] = row
    return rows


A, B, C = (arm(x) for x in "abc")
keys = sorted(set(A) & set(B) & set(C))
candidates = [k for k in keys if A[k]["exact_match"] == 1 and B[k]["exact_match"] == 0]


# Priority: all three outcomes discordant or C also incorrect; then deterministic hash.
def priority(k):
    a, b, c = (x[k]["exact_match"] for x in (A, B, C))
    return (0 if c == 0 else 1, hashlib.sha256(f"{k[0]}:{k[1]}".encode()).hexdigest())


# Ensure all 14 subjects are represented, choosing one A-correct/B-wrong case each.
selected = []
for subject in sorted({k[0] for k in candidates}):
    selected.append(min((k for k in candidates if k[0] == subject), key=priority))
# Fill to 16 from most informative remaining cases.
remaining = sorted((k for k in candidates if k not in selected), key=priority)
selected.extend(remaining[: 16 - len(selected)])


def summarize(k):
    r = A[k]
    return {
        "subject": k[0],
        "doc_id": k[1],
        "question_id": r["doc"]["question_id"],
        "category": r["doc"]["category"],
        "answer": r["doc"]["answer"],
        "outcomes": {
            name: {
                "exact_match": arm_rows[k]["exact_match"],
                "filtered_resps": arm_rows[k].get("filtered_resps"),
            }
            for name, arm_rows in zip("abc", (A, B, C))
        },
        "prompt_a_messages_json": r["arguments"]["gen_args_0"]["arg_0"],
        "prompt_b_rendered": B[k]["arguments"]["gen_args_0"]["arg_0"],
        "prompt_c_rendered": C[k]["arguments"]["gen_args_0"]["arg_0"],
        "prompt_hashes": {
            "a": r.get("prompt_hash"),
            "b": B[k].get("prompt_hash"),
            "c": C[k].get("prompt_hash"),
        },
    }


OUT.write_text(
    json.dumps(
        {
            "source": "T021 common official MMLU-Pro A/B/C intersection",
            "candidate_count": len(candidates),
            "selection": "one per subject, then highest priority A-correct/B-wrong cases; deterministic SHA256 tie-break",
            "items": [summarize(k) for k in selected],
        },
        indent=2,
        ensure_ascii=False,
    )
    + "\n"
)
print(
    f"{OUT}: selected={len(selected)} subjects={len(set(k[0] for k in selected))} from {len(candidates)} A-correct/B-wrong shared cases"
)
