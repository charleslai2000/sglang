#!/usr/bin/env python3
"""Read-only pairing of selected actual-token traces and official MMLU-Pro samples.

This does not score/change the official task; it reports strict metrics and a
simple terminal-answer diagnostic alongside actual generation divergence data.
"""

import json
import re
import sys
from pathlib import Path

RUNS = Path("/data/sglang-hicache/gemma4-12b/runs")
T021 = RUNS / "t021"
T0212 = RUNS / "t0212"
OUT = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else T0212 / "selected16-sample-crosswalk.json"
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


def read_samples(arm):
    result = {}
    for path in (T021 / arm / "lm-eval").glob("**/samples_mmlu_pro_*.jsonl"):
        subject = path.name.split("samples_mmlu_pro_", 1)[1].split("_2026", 1)[0]
        if subject == "computer_science":
            subject = "computer"
        with path.open() as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    sample = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
                result[(subject, int(sample["doc_id"]))] = sample
    return result


def main():
    generations = {
        "a": json.loads((T0212 / "a-probe-r1/generations.json").read_text())["cases"],
        "c": json.loads((T0212 / "c-probe-r2/generations.json").read_text())["cases"],
    }
    samples = {arm: read_samples(arm) for arm in ("a", "c")}
    indexed = {
        arm: {(x["subject"], int(x["doc_id"])): x for x in rows}
        for arm, rows in generations.items()
    }
    keys = set(indexed["a"]) & set(indexed["c"])
    if len(keys) != 16:
        raise RuntimeError(f"expected 16 token-trace pairs, found {len(keys)}")
    rows = []
    for key in sorted(keys):
        a_ids = indexed["a"][key]["output_ids"]
        c_ids = indexed["c"][key]["output_ids"]
        common = min(len(a_ids), len(c_ids))
        divergence = next((i for i in range(common) if a_ids[i] != c_ids[i]), common)
        entry = {
            "subject": key[0],
            "doc_id": key[1],
            "first_divergence": divergence,
            "a_token_at_divergence": a_ids[divergence]
            if divergence < len(a_ids)
            else None,
            "c_token_at_divergence": c_ids[divergence]
            if divergence < len(c_ids)
            else None,
            "a_output_tokens": len(a_ids),
            "c_output_tokens": len(c_ids),
            "a_final_token": a_ids[-1] if a_ids else None,
            "c_final_token": c_ids[-1] if c_ids else None,
        }
        for arm in ("a", "c"):
            sample = samples[arm].get(key)
            if sample is None:
                raise RuntimeError(f"missing official {arm} sample {key}")
            target = str(sample["target"]).strip().upper()[:1]
            prediction = terminal_letter(sample["resps"][0][0])
            entry[arm] = {
                "strict_correct": bool(float(sample.get("exact_match") or 0.0)),
                "filtered_response": (sample.get("filtered_resps") or [None])[0],
                "target": target,
                "simple_terminal_letter": prediction,
                "simple_terminal_correct": prediction == target,
                "response_chars": len(sample["resps"][0][0]),
                "prompt_hash": sample.get("prompt_hash"),
            }
        rows.append(entry)
    OUT.write_text(json.dumps({"cases": rows}, indent=2) + "\n")
    print(f"wrote {OUT} ({len(rows)} paired cases)")
    for row in rows:
        print(
            row["subject"],
            row["doc_id"],
            "div",
            row["first_divergence"],
            "A/C",
            row["a"]["strict_correct"],
            row["c"]["strict_correct"],
            row["c"]["simple_terminal_correct"],
        )


if __name__ == "__main__":
    main()
