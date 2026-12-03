#!/usr/bin/env python3
"""Reconcile matched-set sequential/concurrent completions and native A/C matrices."""

import argparse, json, pathlib, re, collections

p = argparse.ArgumentParser()
p.add_argument("--serial", required=True)
p.add_argument("--concurrent", required=True)
p.add_argument("--native-a", required=True)
p.add_argument("--native-c", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
P = [
    re.compile(r"answer\s+is\s*\(?\s*([A-J])\s*\)?", re.I),
    re.compile(r"\banswer\s*[:\-]\s*\**\s*\(?\s*([A-J])\b", re.I),
    re.compile(r"\(\s*([A-J])\s*\)\s*[.\s]*$"),
    re.compile(r"\b([A-J])\s*\)?\s*[.\s]*$"),
]


def ans(s):
    for pat in P:
        m = pat.findall(s or "")
        if m:
            return m[-1].upper()
    return None


S = json.load(open(a.serial))["rows"]
C = json.load(open(a.concurrent))["rows"]
A = json.load(open(a.native_a))["rows"]
N = json.load(open(a.native_c))["rows"]
sd = {r["key"]: r for r in S}
cd = {r["key"]: r for r in C}
if len(sd) != len(S) or len(cd) != len(C):
    raise SystemExit("duplicate keys in single-phase input")
keys = sorted(set(sd) & set(cd))
pairs = []
for k in keys:
    x, y = sd[k], cd[k]
    pairs.append(
        {
            "key": k,
            "target": x["target"],
            "serial_letter": ans(x["completion"]),
            "concurrent_letter": ans(y["completion"]),
            "serial_target": ans(x["completion"]) == x["target"],
            "concurrent_target": ans(y["completion"]) == y["target"],
            "same_letter": ans(x["completion"]) == ans(y["completion"]),
            "same_finish": x["finish_reason"] == y["finish_reason"],
            "serial_tokens": x["usage"]["completion_tokens"],
            "concurrent_tokens": y["usage"]["completion_tokens"],
            "serial_finish": x["finish_reason"],
            "concurrent_finish": y["finish_reason"],
            "serial_elapsed_s": x["elapsed_s"],
            "concurrent_elapsed_s": y["elapsed_s"],
        }
    )
summary = {
    "matched_n": len(keys),
    "serial_n": len(S),
    "concurrent_n": len(C),
    "letter_matches": sum(x["same_letter"] for x in pairs),
    "finish_matches": sum(x["same_finish"] for x in pairs),
    "serial_targets": sum(x["serial_target"] for x in pairs),
    "concurrent_targets": sum(x["concurrent_target"] for x in pairs),
    "differences": [x for x in pairs if not x["same_letter"] or not x["same_finish"]],
}
# Compare the exact completion-endpoint C request to the /generate C diagnostic for common 32 keys.
A = {(r["key"], r["thinking"], r["budget"]): r for r in A}
N = {(r["key"], r["thinking"], r["budget"]): r for r in N}
endpoint = {r["key"]: r for r in C}
native = []
for k in sorted(set(endpoint) & {q[0] for q in N if q[1:] == ("off", 1024)}):
    x = endpoint[k]
    y = N[k, "off", 1024]
    native.append(
        {
            "key": k,
            "target": x["target"],
            "completions_letter": ans(x["completion"]),
            "generate_letter": ans(y["text"]),
            "same_letter": ans(x["completion"]) == ans(y["text"]),
            "completion_finish": x["finish_reason"],
            "generate_finish": y["finish"]["finish_reason"],
            "completion_tokens": x["usage"]["completion_tokens"],
            "generate_tokens": y["generated_token_count"],
        }
    )
out = {
    "scope_warning": "Native diagnostic extraction, not official lm_eval score. Compare endpoint path with exact prompt IDs.",
    "serial_input": a.serial,
    "concurrent_input": a.concurrent,
    "matched_summary": summary,
    "matched_items": pairs,
    "completions_vs_generate": {
        "n": len(native),
        "same_letter": sum(x["same_letter"] for x in native),
        "differences": [x for x in native if not x["same_letter"]],
    },
}
pathlib.Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
print(
    json.dumps(
        {"summary": summary, "completions_vs_generate": out["completions_vs_generate"]},
        indent=2,
    )
)
