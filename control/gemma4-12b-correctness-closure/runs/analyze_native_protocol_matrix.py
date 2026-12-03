#!/usr/bin/env python3
"""Analyze paired native A/C protocol matrix with the T021 permissive parser."""

import argparse, collections, json, pathlib, re

p = argparse.ArgumentParser()
p.add_argument("--a", required=True)
p.add_argument("--c", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
PAT = [
    re.compile(r"answer\s+is\s*\(?\s*([A-J])\s*\)?", re.I),
    re.compile(r"\banswer\s*[:\-]\s*\**\s*\(?\s*([A-J])\b", re.I),
    re.compile(r"\(\s*([A-J])\s*\)\s*[.\s]*$"),
    re.compile(r"\b([A-J])\s*\)?\s*[.\s]*$"),
]


def answer(s):
    for pat in PAT:
        matches = pat.findall(s or "")
        if matches:
            return matches[-1].upper()
    return None


A = json.load(open(a.a))["rows"]
C = json.load(open(a.c))["rows"]
ai = {(r["key"], r["thinking"], r["budget"]): r for r in A}
ci = {(r["key"], r["thinking"], r["budget"]): r for r in C}
if len(ai) != len(A) or len(ci) != len(C):
    raise SystemExit("duplicate matrix keys")
keys = sorted(set(ai) & set(ci))
summary = {}
items = []
for mode, budget in sorted({(k[1], k[2]) for k in keys}):
    rows = []
    for k in keys:
        if k[1:] != (mode, budget):
            continue
        x, y = ai[k], ci[k]
        la, lc = answer(x["text"]), answer(y["text"])
        rows.append((x, y, la, lc))
        items.append(
            {
                "key": k[0],
                "mode": mode,
                "budget": budget,
                "target": x["target"],
                "A_letter": la,
                "C_letter": lc,
                "A_target": la == x["target"],
                "C_target": lc == y["target"],
                "letters_match": la == lc,
                "same_ids": x["output_ids"] == y["output_ids"],
                "A_tokens": x["generated_token_count"],
                "C_tokens": y["generated_token_count"],
                "A_finish": x["finish"],
                "C_finish": y["finish"],
            }
        )
    summary[f"{mode}|{budget}"] = {
        "n": len(rows),
        "letters_match": sum(z[2] == z[3] for z in rows),
        "A_target": sum(z[2] == z[0]["target"] for z in rows),
        "C_target": sum(z[3] == z[1]["target"] for z in rows),
        "identical_ids": sum(z[0]["output_ids"] == z[1]["output_ids"] for z in rows),
        "A_budget_hits": sum(z[0]["generated_token_count"] == budget for z in rows),
        "C_budget_hits": sum(z[1]["generated_token_count"] == budget for z in rows),
        "A_finish_counts": dict(
            collections.Counter(str(z[0]["finish"]["finish_reason"]) for z in rows)
        ),
        "C_finish_counts": dict(
            collections.Counter(str(z[1]["finish"]["finish_reason"]) for z in rows)
        ),
    }
out = {
    "warning": "Diagnostic parser is copied from T021 reextract.py and is not the official strict MMLU-Pro scorer. This native replay does not replace the official shared-840 score.",
    "a_input": a.a,
    "c_input": a.c,
    "parser_source": "control/gemma4-12b-quality-qualification/runs/reextract.py PATTERNS",
    "count": len(keys),
    "summary": summary,
    "items": items,
}
pathlib.Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
print(json.dumps({"count": out["count"], "summary": summary}, indent=2))
