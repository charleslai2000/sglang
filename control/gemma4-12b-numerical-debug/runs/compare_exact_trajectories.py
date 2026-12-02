#!/usr/bin/env python3
import json
from pathlib import Path

R = Path("/data/sglang-hicache/gemma4-12b/runs/t0211")
ref = json.load(open(R / "reference-bf16/logits.json"))
stock = json.load(open(R / "sglang-bf16-retry2/logits.json"))
exact = json.load(open(R / "sglang-exact-trajectory/logits.json"))
rows = []
for a, b, c in zip(ref["cases"], stock["cases"], exact["cases"]):
    assert (
        (a["subject"], a["doc_id"], a["question_id"])
        == (b["subject"], b["doc_id"], b["question_id"])
        == (c["subject"], c["doc_id"], c["question_id"])
    )
    rt = [int(x) for x in a["response"]["tokens"]]
    st = [int(x[1]) for x in b["output_token_logprobs"]]
    et = [int(x[1]) for x in c["output_token_logprobs"]]

    def prefix(x, y):
        n = 0
        while n < min(len(x), len(y)) and x[n] == y[n]:
            n += 1
        return n

    rows.append(
        {
            "subject": a["subject"],
            "ref_stock_prefix": prefix(rt, st),
            "ref_exact_prefix": prefix(rt, et),
            "stock_exact_prefix": prefix(st, et),
            "ref_stock_equal": rt == st,
            "ref_exact_equal": rt == et,
            "stock_exact_equal": st == et,
        }
    )
out = {
    "n": len(rows),
    "ref_stock_exact_32": sum(r["ref_stock_equal"] for r in rows),
    "ref_exact_linear_exact_32": sum(r["ref_exact_equal"] for r in rows),
    "stock_exact_linear_exact_32": sum(r["stock_exact_equal"] for r in rows),
    "rows": rows,
}
(R / "exact-trajectory-comparison.json").write_text(json.dumps(out, indent=2) + "\n")
print(json.dumps(out, indent=2))
