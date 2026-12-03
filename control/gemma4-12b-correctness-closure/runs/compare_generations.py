#!/usr/bin/env python3
import json, sys

A = json.load(open(sys.argv[1]))
B = json.load(open(sys.argv[2]))
assert len(A["cases"]) == len(B["cases"])
for a, b in zip(A["cases"], B["cases"]):
    x = a["output_ids"]
    y = b["output_ids"]
    n = min(len(x), len(y))
    first = next((i for i in range(n) if x[i] != y[i]), n)
    print(
        a["subject"],
        a["doc_id"],
        "A/C",
        len(x),
        len(y),
        "first",
        first,
        "tokens",
        x[first : first + 1],
        y[first : first + 1],
        "common_prefix",
        first,
        "finish",
        a["finish_reason"],
        b["finish_reason"],
    )
