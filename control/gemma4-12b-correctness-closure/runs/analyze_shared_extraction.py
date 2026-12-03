#!/usr/bin/env python3
"""Offline paired strict-vs-terminal-letter cross-tab for shared MMLU-Pro 840.

Read-only diagnostic; the permissive terminal-letter rule here is explicitly
not the official lm-eval scorer and does not alter the official acceptance.
"""

import collections
import glob
import json
import pathlib
import re
import statistics

BASE = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t021")
OUT = pathlib.Path(
    "/data/sglang-hicache/gemma4-12b/runs/t0212/shared840-extraction-cross-tab.json"
)
PATTERNS = [
    re.compile(r"answer\s+is\s*\(?\s*([A-J])\s*\)?", re.I),
    re.compile(r"\banswer\s*[:\-]\s*\**\s*\(?\s*([A-J])\b", re.I),
    re.compile(r"\(\s*([A-J])\s*\)\s*[.\s]*$"),
    re.compile(r"\b([A-J])\s*\)?\s*[.\s]*$"),
]


def terminal_letter(text):
    for pattern in PATTERNS:
        matches = pattern.findall(text or "")
        if matches:
            return matches[-1].upper()
    return None


def load(arm):
    rows = {}
    run_tag = f"t021-{arm}-mmlu_pro"
    for file_name in glob.glob(
        str(BASE / arm / "lm-eval" / run_tag / "**" / "samples_mmlu_pro_*.jsonl"), recursive=True
    ):
        subject = (
            pathlib.Path(file_name)
            .name.split("samples_mmlu_pro_", 1)[1]
            .split("_2026", 1)[0]
        )
        if subject == "computer_science":
            subject = "computer"
        with open(file_name) as fh:
            for line_number, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    sample = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(
                        f"invalid JSONL at {file_name}:{line_number}: {exc}"
                    ) from exc
                key = (subject, int(sample["doc_id"]))
                text = sample["resps"][0][0] if sample.get("resps") else ""
                target = str(sample["target"]).strip().upper()[:1]
                prediction = terminal_letter(text)
                rows[key] = {
                    "strict_correct": bool(float(sample.get("exact_match") or 0.0)),
                    "terminal_letter": prediction,
                    "terminal_correct": prediction == target,
                    "target": target,
                    "response_chars": len(text),
                    "filtered_response": (sample.get("filtered_resps") or [None])[0],
                }
    return rows


def main():
    data = {arm: load(arm) for arm in ("a", "c")}
    keys = sorted(set(data["a"]) & set(data["c"]))
    if len(keys) != 840:
        raise RuntimeError(f"expected shared 840, found {len(keys)}")
    counts = collections.Counter()
    by_subject = collections.defaultdict(collections.Counter)
    paired = collections.Counter()
    samples = {}
    for key in keys:
        a, c = (data[arm][key] for arm in ("a", "c"))
        category = f"strict_A{int(a['strict_correct'])}_C{int(c['strict_correct'])}__terminal_A{int(a['terminal_correct'])}_C{int(c['terminal_correct'])}"
        counts[category] += 1
        by_subject[key[0]][category] += 1
        if a["strict_correct"] and not c["strict_correct"]:
            if c["terminal_correct"]:
                disposition = "C target letter found by diagnostic rule; strict extraction failure"
            elif c["terminal_letter"] is None:
                disposition = "C no terminal answer letter found by diagnostic rule"
            else:
                disposition = "C terminal answer letter differs from target"
            paired[disposition] += 1
        samples[f"{key[0]}:{key[1]}"] = {
            "A": a,
            "C": c,
            "strict_pair": [a["strict_correct"], c["strict_correct"]],
        }
    summary = {
        "n_shared": len(keys),
        "diagnostic_rule": [p.pattern for p in PATTERNS],
        "warning": "Terminal-letter diagnostic is not the official scorer and is not an acceptance metric.",
        "strict_totals": {
            arm: sum(data[arm][k]["strict_correct"] for k in keys) for arm in ("a", "c")
        },
        "terminal_totals": {
            arm: sum(data[arm][k]["terminal_correct"] for k in keys)
            for arm in ("a", "c")
        },
        "strict_vs_terminal_categories": dict(counts),
        "A_strict_correct_C_strict_wrong_breakdown": dict(paired),
        "by_subject": {
            subject: dict(rows) for subject, rows in sorted(by_subject.items())
        },
        "mean_response_chars": {
            arm: statistics.mean(data[arm][k]["response_chars"] for k in keys)
            for arm in ("a", "c")
        },
        "items": samples,
    }
    OUT.write_text(json.dumps(summary, indent=2) + "\n")
    print(
        json.dumps(
            {k: v for k, v in summary.items() if k not in ("items", "by_subject")},
            indent=2,
        )
    )
    print("wrote", OUT)


if __name__ == "__main__":
    main()
