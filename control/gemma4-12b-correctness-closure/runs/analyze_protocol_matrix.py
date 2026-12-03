#!/usr/bin/env python3
"""Analyze paired native generation matrix without changing official scoring."""

import argparse, collections, json, pathlib, re
from transformers import AutoTokenizer

p = argparse.ArgumentParser()
p.add_argument("--a", required=True)
p.add_argument("--c", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
tok = AutoTokenizer.from_pretrained(
    "/data/sglang-hicache/gemma4-12b/model", trust_remote_code=True
)
PAT = [
    re.compile(r"answer\s+is\s*\(?\s*([A-J])\s*\)?", re.I),
    re.compile(r"\banswer\s*[:\-]\s*\**\s*\(?\s*([A-J])\b", re.I),
    re.compile(r"\(\s*([A-J])\s*\)\s*[.\s]*$"),
    re.compile(r"\b([A-J])\s*\)?\s*[.\s]*$"),
]


def answer(s):
    for pat in PAT:
        m = pat.findall(s or "")
        if m:
            return m[-1].upper()
    return None


def load(path):
    return json.load(open(path))["rows"]


A, C = load(a.a), load(a.c)
idx = {(r["key"], r["thinking"], r["budget"]): r for r in A}
jdx = {(r["key"], r["thinking"], r["budget"]): r for r in C}
keys = sorted(set(idx) & set(jdx))
summary = collections.defaultdict(collections.Counter)
details = []
for k in keys:
    x, y = idx[k], jdx[k]
    pair = {}
    for arm, r in [("a", x), ("c", y)]:
        text = r["text"]
        letter = answer(text)
        n = len(r["output_ids"])
        ending = r["output_ids"][-1] if n else None
        # Termination classification is based on native API metadata plus actual IDs.
        f = r["finish"]
        reason = f.get("finish_reason")
        stopword = f.get("stopping_word") or f.get("stop_reason")
        term = "budget_or_other"
        if ending in (1, 106, 50):
            term = "EOS/turn-token"
        if stopword:
            term = "stop-string"
        if reason and (
            "length" in str(reason).lower() or "limit" in str(reason).lower()
        ):
            term = "budget"
        pair[arm] = {
            "tokens": n,
            "finish": reason,
            "stop": stopword,
            "last_id": ending,
            "strict_like_diagnostic_letter": letter,
            "target_letter": letter == r["target"],
            "text": text,
            "term_class": term,
            "reasoning_token_ids_present": [
                i
                for i in r["output_ids"]
                if i in (98, 100, 101, 102, 103, 104, 105, 106)
            ][:30],
        }
        summary[(k[1], k[2])][arm + "_n"] += 1
        summary[(k[1], k[2])][arm + "_tok"] += n
    agree = x["output_ids"] == y["output_ids"]
    summary[(k[1], k[2])]["identical_tokens"] += int(agree)
    summary[(k[1], k[2])]["same_diagnostic_letter"] += int(
        answer(x["text"]) == answer(y["text"])
    )
    details.append(
        {
            "key": k[0],
            "thinking": k[1],
            "budget": k[2],
            "target": x["target"],
            "A": pair["a"],
            "C": pair["c"],
            "identical_token_sequence": agree,
            "first_token_divergence": next(
                (
                    i
                    for i, (u, v) in enumerate(zip(x["output_ids"], y["output_ids"]))
                    if u != v
                ),
                min(len(x["output_ids"]), len(y["output_ids"])),
            ),
            "official_T021_strict_pair": x["strict_pair"],
        }
    )
out = {
    "warning": "Diagnostic terminal-letter parser is not official scorer; no scoring change. Native endpoint returns raw IDs, finish reason and stop metadata.",
    "count": len(keys),
    "summary": {f"{k[0]}|budget{k[1]}": dict(v) for k, v in summary.items()},
    "cases": details,
}
pathlib.Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
print(
    json.dumps({"count": len(keys), "summary": out["summary"], "out": a.out}, indent=2)
)
