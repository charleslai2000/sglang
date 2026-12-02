#!/usr/bin/env python3
"""Compare matched-BF16-KV next-token top-k distributions at each frozen prompt."""

import json, math
from pathlib import Path

ROOT = Path("/data/sglang-hicache/gemma4-12b/runs/t0211")
ref = json.load(open(ROOT / "reference-bf16/logits.json"))
sgl = json.load(open(ROOT / "sglang-bf16-retry2/logits.json"))
assert len(ref["cases"]) == len(sgl["cases"]) == 16
rows = []
for a, b in zip(ref["cases"], sgl["cases"]):
    assert (a["subject"], a["doc_id"], a["question_id"]) == (
        b["subject"],
        b["doc_id"],
        b["question_id"],
    )
    ar = a["response"]
    assert ar["tokens_evaluated"] == a["input_token_count"]
    assert b["prompt_tokens"] == a["input_token_count"] and b["cached_tokens"] == 0
    # llama.cpp completion_probabilities[0] and SGLang output_top_logprobs[0]
    # are both the next-token distribution immediately after the identical prompt.
    at = ar["completion_probabilities"][0]["top_logprobs"]
    bt = b["output_top_logprobs"][0]
    av = {int(x["id"]): float(x["logprob"]) for x in at}
    bv = {int(x[1]): float(x[0]) for x in bt}
    ai = int(at[0]["id"])
    bi = int(bt[0][1])
    common = set(av) & set(bv)
    deltas = [abs(av[i] - bv[i]) for i in common]
    rows.append(
        {
            "subject": a["subject"],
            "doc_id": a["doc_id"],
            "question_id": a["question_id"],
            "prompt_tokens": a["input_token_count"],
            "llama_top1": ai,
            "sglang_top1": bi,
            "top1_match": ai == bi,
            "top20_overlap": len(common),
            "top20_jaccard": len(common) / len(set(av) | set(bv)),
            "common_top20_max_abs_logprob_delta": max(deltas) if deltas else None,
            "common_top20_mean_abs_logprob_delta": sum(deltas) / len(deltas)
            if deltas
            else None,
            "llama_top1_logprob": av[ai],
            "sglang_top1_logprob": bv[bi],
            "llama_first_generated_id": int(ar["tokens"][0]),
            "sglang_first_generated_id": int(b["output_token_logprobs"][0][1]),
        }
    )
summary = {
    "comparison": "first next-token distribution after identical prompt IDs, llama.cpp and SGLang, both BF16 KV",
    "n": len(rows),
    "top1_matches": sum(x["top1_match"] for x in rows),
    "mean_top20_overlap": sum(x["top20_overlap"] for x in rows) / len(rows),
    "mean_top20_jaccard": sum(x["top20_jaccard"] for x in rows) / len(rows),
    "rows": rows,
}
(ROOT / "first-step-comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
for r in rows:
    print(
        r["subject"],
        "top1",
        r["llama_top1"],
        r["sglang_top1"],
        "overlap",
        r["top20_overlap"],
        "max|dlogp|",
        r["common_top20_max_abs_logprob_delta"],
    )
