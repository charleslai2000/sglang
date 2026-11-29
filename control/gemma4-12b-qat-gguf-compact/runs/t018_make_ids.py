#!/usr/bin/env python3
"""T018: freeze one token sequence so every arm sees identical input ids."""

from __future__ import annotations

import json
import os

from transformers import AutoTokenizer

MODEL_DIR = "/data/sglang-hicache/gemma4-12b/model"
OUT = os.environ.get(
    "T018_IDS",
    "/data/sglang-hicache/gemma4-12b/runs/t018-fixed-ids.json",
)
TARGET = int(os.environ.get("T018_IDS_TOKENS", "1600"))

FILLER = (
    "The KV cache stores the key and value projections of every processed token so "
    "that later steps do not recompute them. Prefix sharing amortises prefill, and a "
    "three tier hierarchy moves cold entries to host memory and then to disk. "
)


def main() -> None:
    tok = AutoTokenizer.from_pretrained(MODEL_DIR)
    ids = tok(FILLER * 200)["input_ids"]
    head = tok(
        "Explain how a radix tree serves shared prefixes in a batch.",
        add_special_tokens=False,
    )["input_ids"]
    ids = head + ids[: TARGET - len(head)]
    payload = {
        "source": "filler+instruction",
        "tokens": len(ids),
        "ids": ids,
    }
    with open(OUT, "w") as handle:
        json.dump(payload, handle)
    print(json.dumps({k: v for k, v in payload.items() if k != "ids"}))
    print("first ids", ids[:8], "last ids", ids[-4:], "out", OUT)


if __name__ == "__main__":
    main()
