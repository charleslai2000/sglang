#!/usr/bin/env python3
"""Compare independently tokenized A/C prompts for a frozen fixture."""

import hashlib
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
a = [
    json.loads(x)
    for x in (root / "a-generate/generate-prompts.jsonl").read_text().splitlines()
]
c = [
    json.loads(x)
    for x in (root / "c-generate/generate-prompts.jsonl").read_text().splitlines()
]
assert len(a) == len(c) == 4200
assert [r["key"] for r in a] == [r["key"] for r in c]
mismatch = [
    i for i, (x, y) in enumerate(zip(a, c)) if x["prompt_ids"] != y["prompt_ids"]
]
report = {
    "n": 4200,
    "prompt_id_equal_count": 4200 - len(mismatch),
    "prompt_id_mismatch_count": len(mismatch),
    "mismatch_indices_first_20": mismatch[:20],
    "a_prompt_file_sha256": hashlib.sha256(
        (root / "a-generate/generate-prompts.jsonl").read_bytes()
    ).hexdigest(),
    "c_prompt_file_sha256": hashlib.sha256(
        (root / "c-generate/generate-prompts.jsonl").read_bytes()
    ).hexdigest(),
    "itemwise_prompt_token_counts_equal": sum(
        len(x["prompt_ids"]) == len(y["prompt_ids"]) for x, y in zip(a, c)
    ),
}
(root / "prompt-parity.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
if mismatch:
    raise SystemExit("A/C live prompt IDs mismatch")
