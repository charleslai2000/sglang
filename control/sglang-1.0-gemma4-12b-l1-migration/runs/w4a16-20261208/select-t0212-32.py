#!/usr/bin/env python3
"""Freeze a deterministic 32-item slice from the historical T021.2 protocol cases."""

import hashlib
import json
import pathlib

source = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t0212/protocol-cases.json")
output = pathlib.Path(__file__).with_name("t0212-32-frozen.json")
data = json.loads(source.read_text())
cases = data["cases"]
selected = cases[:32]
assert len(selected) == 32
record = {
    "source": str(source),
    "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "selection": "first 32 records in frozen source order; IDs and target labels copied before any run",
    "count": len(selected),
    "cases": [
        {
            "key": c["key"],
            "subject": c["subject"],
            "doc_id": c["doc_id"],
            "question_id": c["question_id"],
            "target": c["target"],
            "prompt_ids": c["prompt_ids_off"],
        }
        for c in selected
    ],
}
output.write_text(json.dumps(record, indent=2) + "\n")
print(f"wrote {output}; sha256={hashlib.sha256(output.read_bytes()).hexdigest()}")
