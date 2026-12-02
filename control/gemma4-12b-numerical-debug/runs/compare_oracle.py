#!/usr/bin/env python3
"""Compare optimized/reference/exact-linear next-token distributions at fixed prompts."""

import json, math
from pathlib import Path

R = Path("/data/sglang-hicache/gemma4-12b/runs/t0211")
a = json.load(open(R / "reference-bf16/logits.json"))
b = json.load(open(R / "sglang-bf16-retry2/logits.json"))
c = json.load(open(R / "sglang-exact/logits.json"))
rows = []


def dist(case):
    return {int(x[1]): float(x[0]) for x in case["output_top_logprobs"][0]}


for x, y, z in zip(a["cases"], b["cases"], c["cases"]):
    assert (
        (x["subject"], x["doc_id"], x["question_id"])
        == (y["subject"], y["doc_id"], y["question_id"])
        == (z["subject"], z["doc_id"], z["question_id"])
    )
    ar = x["response"]["completion_probabilities"][0]["top_logprobs"]
    ad = {int(t["id"]): float(t["logprob"]) for t in ar}
    bd = dist(y)
    cd = dist(z)
    assert (
        y["cached_tokens"] == z["cached_tokens"] == 0
        and y["prompt_tokens"] == z["prompt_tokens"] == x["input_token_count"]
    )

    def pair(p, q):
        k = set(p) & set(q)
        ds = [abs(p[i] - q[i]) for i in k]
        return {
            "overlap": len(k),
            "mean_abs_logp_delta": sum(ds) / len(ds),
            "max_abs_logp_delta": max(ds),
            "top1_match": max(p, key=p.get) == max(q, key=q.get),
            "top1_logp_delta": p[max(p, key=p.get)] - q[max(q, key=q.get)],
        }

    rows.append(
        {
            "subject": x["subject"],
            "doc_id": x["doc_id"],
            "question_id": x["question_id"],
            "llama_vs_stock": pair(ad, bd),
            "llama_vs_exact": pair(ad, cd),
            "stock_vs_exact": pair(bd, cd),
        }
    )
summary = {
    "method": "Same exact prompt token IDs; compare top-20 next-token distributions. llama.cpp BF16 KV reference; SGLang stock BF16 KV; SGLang `SGLANG_GGUF_EXACT_LINEAR=1` FP32 linear oracle, BF16 KV. Top-20 overlap only; this is not full-vocabulary KL or full logits.",
    "n": len(rows),
}
for k in ("llama_vs_stock", "llama_vs_exact", "stock_vs_exact"):
    summary[k] = {
        "top1_matches": sum(r[k]["top1_match"] for r in rows),
        "mean_overlap": sum(r[k]["overlap"] for r in rows) / len(rows),
        "mean_mean_abs_logp_delta": sum(r[k]["mean_abs_logp_delta"] for r in rows)
        / len(rows),
        "mean_max_abs_logp_delta": sum(r[k]["max_abs_logp_delta"] for r in rows)
        / len(rows),
    }
summary["rows"] = rows
(R / "oracle-comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
for r in rows:
    print(
        r["subject"],
        "A/B Δ",
        round(r["llama_vs_stock"]["mean_abs_logp_delta"], 3),
        "A/oracle Δ",
        round(r["llama_vs_exact"]["mean_abs_logp_delta"], 3),
        "stock/oracle Δ",
        round(r["stock_vs_exact"]["mean_abs_logp_delta"], 3),
        "tops",
        r["llama_vs_stock"]["top1_match"],
        r["llama_vs_exact"]["top1_match"],
    )
