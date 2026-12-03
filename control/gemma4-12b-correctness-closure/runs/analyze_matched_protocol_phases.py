#!/usr/bin/env python3
"""Analyze matched protocol phases from a completions replay."""

import argparse, collections, json, pathlib, re

p = argparse.ArgumentParser()
p.add_argument("--results", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
PAT = re.compile(r"answer\s+is\s*\(?\s*([A-J])\s*\)?")


def letter(text):
    m = PAT.findall(text or "")
    return m[-1] if m else None


D = json.load(open(a.results))
groups = {}
for row in D["rows"]:
    phase = row["phase_index"]
    groups.setdefault(phase, {})
    if row["key"] in groups[phase]:
        raise SystemExit(f"duplicate phase={phase} key={row['key']}")
    groups[phase][row["key"]] = row
phase_ids = sorted(groups)
if len(phase_ids) != 2:
    raise SystemExit(f"expected exactly two phases, got {phase_ids}")
sid, cid = phase_ids
if set(groups[sid]) != set(groups[cid]):
    raise SystemExit("phase key sets differ")
items = []
for k in sorted(groups[sid]):
    s, c = groups[sid][k], groups[cid][k]
    sl, cl = letter(s["completion"]), letter(c["completion"])
    items.append(
        {
            "key": k,
            "target": s["target"],
            "serial_letter": sl,
            "concurrent_letter": cl,
            "serial_target": sl == s["target"],
            "concurrent_target": cl == c["target"],
            "same_letter": sl == cl,
            "same_finish": s["finish_reason"] == c["finish_reason"],
            "serial_finish": s["finish_reason"],
            "concurrent_finish": c["finish_reason"],
            "serial_completion_tokens": s["usage"]["completion_tokens"],
            "concurrent_completion_tokens": c["usage"]["completion_tokens"],
            "serial_elapsed_s": s["elapsed_s"],
            "concurrent_elapsed_s": c["elapsed_s"],
        }
    )


def summarize(rows):
    return {
        "workers": rows[0]["phase_workers"],
        "n": len(rows),
        "strict_regex_letters": sum(letter(x["completion"]) is not None for x in rows),
        "target_letters": sum(letter(x["completion"]) == x["target"] for x in rows),
        "finish_counts": dict(collections.Counter(x["finish_reason"] for x in rows)),
    }


summary = {
    "run": a.results,
    "seed": D.get("seed"),
    "stop": D.get("stop"),
    "phase0": summarize(list(groups[sid].values())),
    "phase1": summarize(list(groups[cid].values())),
    "matched_items": len(items),
    "same_answer_letter": sum(x["same_letter"] for x in items),
    "same_finish_category": sum(x["same_finish"] for x in items),
    "answer_or_finish_differences": [
        x for x in items if not x["same_letter"] or not x["same_finish"]
    ],
    "target_outcome_changes": [
        x for x in items if x["serial_target"] != x["concurrent_target"]
    ],
}
pathlib.Path(a.out).write_text(json.dumps(summary, indent=2) + "\n")
print(
    json.dumps(
        {
            k: v
            for k, v in summary.items()
            if k not in ("answer_or_finish_differences", "target_outcome_changes")
        },
        indent=2,
    )
)
print(
    "answer_or_finish_differences",
    len(summary["answer_or_finish_differences"]),
    "target_outcome_changes",
    len(summary["target_outcome_changes"]),
)
