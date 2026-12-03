#!/usr/bin/env python3
"""Pair Question:-only and Question:+EOS-stop completion endpoint responses."""

import argparse
import json
import pathlib
import re

PATTERN = re.compile(r"answer is \(?([ABCDEFGHIJ])\)?")


def read(path):
    obj = json.loads(pathlib.Path(path).read_text())
    rows = {row["key"]: row for row in obj["rows"]}
    result = {}
    for key, row in rows.items():
        match = PATTERN.search(row["text"])
        letter = match.group(1) if match else None
        result[key] = {
            "letter": letter,
            "target": row["target"],
            "correct": letter == row["target"],
            "finish": row["finish_reason"],
            "usage": row["usage"],
            "chars": len(row["text"]),
        }
    return obj, result


p = argparse.ArgumentParser()
p.add_argument("--question-only", required=True)
p.add_argument("--question-eos", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
meta0, q = read(a.question_only)
meta1, qe = read(a.question_eos)
keys = sorted(set(q) & set(qe))
if len(keys) != len(q) or len(keys) != len(qe):
    raise SystemExit("key sets differ")
diff = [
    k
    for k in keys
    if q[k]["letter"] != qe[k]["letter"] or q[k]["finish"] != qe[k]["finish"]
]
changes = [k for k in keys if q[k]["correct"] != qe[k]["correct"]]
report = {
    "n": len(keys),
    "conditions": {
        "question_only": {k: v for k, v in meta0.items() if k != "rows"},
        "question_and_eos": {k: v for k, v in meta1.items() if k != "rows"},
    },
    "question_only_correct": sum(q[k]["correct"] for k in keys),
    "question_and_eos_correct": sum(qe[k]["correct"] for k in keys),
    "correctness_changed": len(changes),
    "letter_or_finish_changed": len(diff),
    "finish_counts_question_only": {},
    "finish_counts_question_and_eos": {},
    "changed_cases": [],
}
for field, rows in [
    ("finish_counts_question_only", q),
    ("finish_counts_question_and_eos", qe),
]:
    for key in keys:
        finish = rows[key]["finish"] or "missing"
        report[field][finish] = report[field].get(finish, 0) + 1
for key in diff:
    report["changed_cases"].append(
        {
            "key": key,
            "question_only": q[key],
            "question_and_eos": qe[key],
            "correctness_changed": key in changes,
        }
    )
pathlib.Path(a.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
print(json.dumps({k: v for k, v in report.items() if k != "changed_cases"}, indent=2))
