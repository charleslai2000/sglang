#!/usr/bin/env python3
"""T018: compare per-position logprobs of two arms and localise divergence.

Usage: t018_compare_logits.py <a.json> <b.json> <out.json> [label-a] [label-b]

Reports, per prompt length: mean/max |delta logprob| over the positions both arms
scored, argmax agreement, the first position where the argmax differs, and the
same statistics restricted to the last 64 positions (the ones that decide the
next token). "A" is normally the FP32 oracle.
"""

from __future__ import annotations

import json
import sys


def score_list(case):
    """[(position, logprob, top_ids)] with Nones dropped."""
    logprobs = case.get("input_logprobs") or []
    tops = case.get("input_top_logprobs") or []
    out = []
    for index, entry in enumerate(logprobs):
        value = entry[0] if isinstance(entry, (list, tuple)) else entry
        if value is None:
            continue
        top = tops[index] if index < len(tops) else None
        top_ids = []
        if top:
            for item in top:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    top_ids.append(item[1])
        out.append((index, float(value), top_ids))
    return out


def compare(a_case, b_case):
    a = score_list(a_case)
    b = score_list(b_case)
    common = min(len(a), len(b))
    a, b = a[:common], b[:common]
    if not common:
        return {"positions": 0}
    deltas = [abs(x[1] - y[1]) for x, y in zip(a, b)]
    argmax_agree = sum(1 for x, y in zip(a, b) if x[2] and y[2] and x[2][0] == y[2][0])
    first_argmax_split = next(
        (x[0] for x, y in zip(a, b) if x[2] and y[2] and x[2][0] != y[2][0]), None
    )
    tail = deltas[-64:]
    # where the cumulative error grows past 0.01 / 0.1 nats
    crossed = {}
    running = 0.0
    for index, delta in zip((x[0] for x in a), deltas):
        running += delta
        for threshold in (0.01, 0.1, 1.0):
            key = str(threshold)
            if key not in crossed and running > threshold * 10:
                crossed[key] = index
    return {
        "positions": common,
        "mean_abs_dlogp": round(sum(deltas) / common, 6),
        "max_abs_dlogp": round(max(deltas), 6),
        "mean_abs_dlogp_last64": round(sum(tail) / len(tail), 6),
        "max_abs_dlogp_last64": round(max(tail), 6),
        "argmax_agreement": f"{argmax_agree}/{common}",
        "argmax_agreement_frac": round(argmax_agree / common, 4),
        "first_argmax_split_position": first_argmax_split,
        "output_ids_equal": a_case.get("output_ids") == b_case.get("output_ids"),
        "text_a": (a_case.get("text") or "")[:80],
        "text_b": (b_case.get("text") or "")[:80],
    }


def main() -> None:
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    a_path, b_path, out_path = sys.argv[1:4]
    label_a = sys.argv[4] if len(sys.argv) > 4 else "a"
    label_b = sys.argv[5] if len(sys.argv) > 5 else "b"
    a = json.load(open(a_path))
    b = json.load(open(b_path))
    result = {
        "a": label_a,
        "b": label_b,
        "a_file": a_path,
        "b_file": b_path,
        "cases": {},
    }
    worst = 0.0
    for length in sorted(set(a["cases"]) & set(b["cases"]), key=int):
        case = compare(a["cases"][length], b["cases"][length])
        case["prompt_tokens"] = {
            label_a: a["cases"][length].get("prompt_tokens"),
            label_b: b["cases"][length].get("prompt_tokens"),
        }
        result["cases"][length] = case
        worst = max(worst, case.get("max_abs_dlogp") or 0.0)
        print(
            f"len={length:>5} positions={case['positions']:>5} "
            f"mean|d|={case.get('mean_abs_dlogp')} max|d|={case.get('max_abs_dlogp')} "
            f"argmax={case.get('argmax_agreement')} "
            f"first_split={case.get('first_argmax_split_position')} "
            f"ids_equal={case.get('output_ids_equal')}",
            flush=True,
        )
    result["worst_max_abs_dlogp"] = worst
    with open(out_path, "w") as handle:
        json.dump(result, handle, indent=1)
    print("wrote", out_path)


if __name__ == "__main__":
    main()
