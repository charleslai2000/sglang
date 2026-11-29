#!/usr/bin/env python3
"""Compare two `t017_ab_client.py` records: greedy ids, per-position logprobs and
the top-k alternatives, for every case."""

from __future__ import annotations

import json
import sys


def flatten(logprobs):
    if not logprobs:
        return []
    return [
        entry[0] if isinstance(entry, (list, tuple)) else entry for entry in logprobs
    ]


def top_sets(top, n: int = 5):
    if not top:
        return []
    out = []
    for position in top:
        if not position:
            out.append([])
            continue
        out.append([int(item[0]) for item in position[:n]])
    return out


def compare(a: dict, b: dict) -> dict:
    rows = {}
    for case in sorted(set(a["cases"]) & set(b["cases"])):
        ca, cb = a["cases"][case], b["cases"][case]
        if "error" in ca or "error" in cb:
            rows[case] = {"error": [ca.get("error"), cb.get("error")]}
            continue
        la, lb = flatten(ca.get("input_logprobs")), flatten(cb.get("input_logprobs"))
        oa, ob = flatten(ca.get("output_logprobs")), flatten(cb.get("output_logprobs"))
        diffs = [abs(x - y) for x, y in zip(la, lb) if x is not None and y is not None]
        odiffs = [abs(x - y) for x, y in zip(oa, ob) if x is not None and y is not None]
        ta, tb = top_sets(ca.get("top_logprobs")), top_sets(cb.get("top_logprobs"))
        same_top = sum(1 for x, y in zip(ta, tb) if x == y)
        argmax_pairs = [(x[0], y[0]) for x, y in zip(ta, tb) if x and y]
        argmax_agree = sum(1 for x, y in argmax_pairs if x == y)
        overlap = [
            len(set(x) & set(y)) / max(len(set(x)), 1)
            for x, y in zip(ta, tb) if x and y
        ]
        rows[case] = {
            "output_ids_equal": ca.get("output_ids") == cb.get("output_ids"),
            "prompt_tokens": [ca.get("prompt_tokens"), cb.get("prompt_tokens")],
            "positions_compared": len(diffs),
            "max_abs_logprob_diff": max(diffs) if diffs else None,
            "mean_abs_logprob_diff": (sum(diffs) / len(diffs)) if diffs else None,
            "max_abs_output_logprob_diff": max(odiffs) if odiffs else None,
            "top5_identical_positions": f"{same_top}/{len(ta)}",
            "argmax_agreement": (
                f"{argmax_agree}/{len(argmax_pairs)}" if argmax_pairs else None
            ),
            "argmax_agreement_frac": (
                round(argmax_agree / len(argmax_pairs), 4) if argmax_pairs else None
            ),
            "mean_top5_overlap": round(sum(overlap) / len(overlap), 4) if overlap else None,
            "text_a": (ca.get("text") or "")[:120],
            "text_b": (cb.get("text") or "")[:120],
        }
    worst = max(
        (
            r.get("max_abs_logprob_diff") or 0.0
            for r in rows.values()
            if isinstance(r, dict)
        ),
        default=0.0,
    )
    all_equal = all(
        r.get("output_ids_equal") for r in rows.values() if "output_ids_equal" in r
    )
    return {
        "arm_a": a["arm"],
        "arm_b": b["arm"],
        "cases": rows,
        "worst_max_abs_logprob_diff": worst,
        "all_greedy_ids_equal": all_equal,
        "verdict": "PASS" if all_equal and worst < 0.5 else "FAIL",
    }


def main() -> None:
    a = json.load(open(sys.argv[1]))
    b = json.load(open(sys.argv[2]))
    result = compare(a, b)
    print(json.dumps(result, indent=1)[:4000])
    if len(sys.argv) > 3:
        json.dump(result, open(sys.argv[3], "w"), indent=1)


if __name__ == "__main__":
    main()
