#!/usr/bin/env python3
"""Compare greedy token trajectories and top-k logprobs at shared prompt IDs."""

import json
from pathlib import Path

ROOT = Path("/data/sglang-hicache/gemma4-12b/runs/t0211")
ref = json.load(open(ROOT / "reference-bf16/logits.json"))
sgl = json.load(open(ROOT / "sglang-bf16-retry2/logits.json"))
rows = []
for a, b in zip(ref["cases"], sgl["cases"]):
    assert (a["subject"], a["doc_id"], a["question_id"]) == (
        b["subject"],
        b["doc_id"],
        b["question_id"],
    )
    ar = a["response"]
    assert (
        ar["tokens_evaluated"] == a["input_token_count"]
        and b["prompt_tokens"] == a["input_token_count"]
        and b["cached_tokens"] == 0
    )
    rt = [int(x) for x in ar["tokens"]]
    st = [int(x[1]) for x in b["output_token_logprobs"]]
    matched = 0
    for x, y in zip(rt, st):
        if x != y:
            break
        matched += 1
    top_agree = []
    overlap = []
    common_abs = []
    for i, (ra, sb) in enumerate(
        zip(ar["completion_probabilities"], b["output_top_logprobs"])
    ):
        rtop = ra["top_logprobs"]
        rmap = {int(x["id"]): float(x["logprob"]) for x in rtop}
        smap = {int(x[1]): float(x[0]) for x in sb}
        top_agree.append(int(rtop[0]["id"]) == int(sb[0][1]))
        common = set(rmap) & set(smap)
        overlap.append(len(common))
        if common:
            common_abs.extend(abs(rmap[x] - smap[x]) for x in common)
    rows.append(
        {
            "subject": a["subject"],
            "doc_id": a["doc_id"],
            "question_id": a["question_id"],
            "prompt_tokens": a["input_token_count"],
            "llama_generated": len(rt),
            "sglang_generated": len(st),
            "greedy_prefix_match_tokens": matched,
            "greedy_full_match": matched == min(len(rt), len(st)),
            "llama_first_divergence": rt[matched] if matched < len(rt) else None,
            "sglang_first_divergence": st[matched] if matched < len(st) else None,
            "top1_agree_positions": sum(top_agree),
            "positions_compared": len(top_agree),
            "mean_top20_overlap": sum(overlap) / len(overlap) if overlap else None,
            "mean_abs_logprob_delta_on_common_top20": sum(common_abs) / len(common_abs)
            if common_abs
            else None,
            "max_abs_logprob_delta_on_common_top20": max(common_abs)
            if common_abs
            else None,
        }
    )
summary = {
    "comparison": "greedy continuation token IDs and per-position top-20, matched fixed prompt tokens, BF16 KV",
    "n": len(rows),
    "total_positions_compared": sum(r["positions_compared"] for r in rows),
    "exact_greedy_trajectories": sum(r["greedy_full_match"] for r in rows),
    "mean_greedy_prefix_match_tokens": sum(
        r["greedy_prefix_match_tokens"] for r in rows
    )
    / len(rows),
    "top1_agreement_positions": sum(r["top1_agree_positions"] for r in rows),
    "mean_top20_overlap_across_positions": sum(r["mean_top20_overlap"] for r in rows)
    / len(rows),
    "rows": rows,
}
(ROOT / "trajectory-comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
for r in rows:
    print(
        r["subject"],
        f"prefix={r['greedy_prefix_match_tokens']}/{min(r['llama_generated'], r['sglang_generated'])}",
        f"top1={r['top1_agree_positions']}/{r['positions_compared']}",
        f"overlap={r['mean_top20_overlap']:.2f}",
        f"maxΔ={r['max_abs_logprob_delta_on_common_top20']:.3f}",
    )
