#!/usr/bin/env python3
"""Summarize native C generation metadata for the exact T021 no-terminal subset."""

import argparse, collections, json, pathlib, re

p = argparse.ArgumentParser()
p.add_argument("--results", required=True)
p.add_argument("--cross-tab", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
rows = json.load(open(a.results))["rows"]
cross = json.load(open(a.cross_tab))["items"]
expected = {
    key: value
    for key, value in cross.items()
    if value["strict_pair"] == [True, False] and value["C"]["terminal_letter"] is None
}
by_key = {r["key"]: r for r in rows}
if len(rows) != 136 or set(by_key) != set(expected):
    raise SystemExit(
        f"case identity mismatch: got={len(rows)} unique={len(by_key)} expected={len(expected)}"
    )

# Preserve official extraction as a separate, case-sensitive diagnostic; the
# task's official regex is answer is \(?([ABCDEFGHIJ])\)?.
official_pattern = re.compile(r"answer is \(?([ABCDEFGHIJ])\)?")
diagnostic_patterns = [
    re.compile(r"answer\s+is\s*\(?\s*([A-J])\s*\)?", re.I),
    re.compile(r"\banswer\s*[:\-]\s*\**\s*\(?\s*([A-J])\b", re.I),
    re.compile(r"\(\s*([A-J])\s*\)\s*[.\s]*$"),
    re.compile(r"\b([A-J])\s*\)?\s*[.\s]*$"),
]


def diagnostic(text):
    for pat in diagnostic_patterns:
        found = pat.findall(text or "")
        if found:
            return found[-1].upper()
    return None


finish = collections.Counter()
lengths = []
terminal = collections.Counter()
official_extraction = collections.Counter()
diagnostic_extraction = collections.Counter()
reasoning_ids = collections.Counter()
limited = []
items = []
for r in rows:
    key = r["key"]
    ids = [int(x) for x in r["output_ids"]]
    count = r["generated_token_count"]
    f = r["finish"]["finish_reason"]
    if not isinstance(f, dict) or f.get("type") not in ("stop", "length"):
        raise SystemExit(f"unexpected finish metadata for {key}: {f!r}")
    category = f["type"]
    matched = f.get("matched")
    finish[(category, str(matched))] += 1
    terminal[ids[-1] if ids else None] += 1
    lengths.append(count)
    official = official_pattern.search(r["text"] or "")
    official_letter = official.group(1) if official else None
    diagnostic_letter = diagnostic(r["text"])
    official_extraction[
        (
            "none"
            if official_letter is None
            else ("target" if official_letter == r["target"] else "wrong")
        )
    ] += 1
    diagnostic_extraction[
        (
            "none"
            if diagnostic_letter is None
            else ("target" if diagnostic_letter == r["target"] else "wrong")
        )
    ] += 1
    specials = [i for i in ids if i in (98, 100, 101, 102, 103, 104, 105, 106)]
    reasoning_ids.update(specials)
    if count == 1024:
        limited.append(
            {
                "key": key,
                "target": r["target"],
                "last_token_id": ids[-1] if ids else None,
                "text_tail": (r["text"] or "")[-240:],
            }
        )
    original = expected[key]
    items.append(
        {
            "key": key,
            "target": r["target"],
            "prompt_tokens": r["prompt_tokens"],
            "generated_tokens": count,
            "finish_reason": f,
            "last_token_id": ids[-1] if ids else None,
            "official_regex_letter_case_sensitive": official_letter,
            "diagnostic_terminal_letter_nonofficial": diagnostic_letter,
            "official_T021_strict_correct": original["C"]["strict_correct"],
            "official_response_chars": original["C"]["response_chars"],
            "reasoning_and_turn_special_ids": specials,
            "text": r["text"],
        }
    )

out = {
    "warning": "This is a protocol/metadata audit, not a rerun of the official scorer. The original official response and score are preserved unchanged.",
    "input_results": a.results,
    "exact_cross_tab_subset": a.cross_tab,
    "count": len(rows),
    "budgets": [1024],
    "thinking": "off",
    "finish_reason_counts": {f"{k[0]}|matched={k[1]}": v for k, v in finish.items()},
    "last_token_id_counts": {str(k): v for k, v in terminal.items()},
    "generated_token_count": {
        "min": min(lengths),
        "median": sorted(lengths)[len(lengths) // 2],
        "max": max(lengths),
        "mean": sum(lengths) / len(lengths),
    },
    "budget_limited_cases": limited,
    "reasoning_and_turn_special_id_counts": {
        str(k): v for k, v in reasoning_ids.items()
    },
    "official_case_sensitive_regex_diagnostic_counts": dict(official_extraction),
    "nonofficial_terminal_letter_diagnostic_counts": dict(diagnostic_extraction),
    "items": items,
}
pathlib.Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
print(
    json.dumps(
        {
            k: out[k]
            for k in (
                "count",
                "finish_reason_counts",
                "last_token_id_counts",
                "generated_token_count",
                "budget_limited_cases",
                "official_case_sensitive_regex_diagnostic_counts",
                "nonofficial_terminal_letter_diagnostic_counts",
            )
        },
        indent=2,
    )
)
