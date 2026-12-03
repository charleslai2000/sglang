#!/usr/bin/env python3
"""Paired strict/extraction analysis of the protocol-corrected official A/C replay."""

import argparse
import glob
import json
import math
import pathlib
import random
import re
import statistics

LETTER = re.compile(r"the answer is\s*\(([A-J])\)", re.IGNORECASE)


def load(root):
    items = {}
    for path in sorted(
        glob.glob(
            str(pathlib.Path(root) / "lm_eval" / "**" / "samples_mmlu_pro_*.jsonl"),
            recursive=True,
        )
    ):
        name = pathlib.Path(path).name
        subject = name.split("samples_mmlu_pro_", 1)[1].split("_20", 1)[0]
        with open(path) as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                key = (subject, int(r["doc_id"]))
                response = (r.get("resps") or [[""]])[0][0] or ""
                match = LETTER.search(response)
                target = str(r["target"]).strip().upper()[:1]
                doc = r["doc"]
                fixture_identity = {
                    "question_id": doc.get("question_id"),
                    "question": doc.get("question"),
                    "options": doc.get("options"),
                    "answer": doc.get("answer"),
                    "answer_index": doc.get("answer_index"),
                }
                items[key] = {
                    "strict": float(r.get("exact_match", 0.0)),
                    "target": target,
                    "extracted": match.group(1).upper() if match else None,
                    "response_chars": len(response),
                    "fixture_identity": fixture_identity,
                }
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True)
    ap.add_argument("--c", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bootstrap", type=int, default=30000)
    args = ap.parse_args()
    a, c = load(args.a), load(args.c)
    keys = sorted(set(a) & set(c))
    only_a, only_c = sorted(set(a) - set(c)), sorted(set(c) - set(a))
    if len(keys) != 840:
        raise SystemExit(
            f"Expected 840 paired items, got {len(keys)} (A={len(a)}, C={len(c)})"
        )
    if any(
        a[k]["target"] != c[k]["target"]
        or a[k]["fixture_identity"] != c[k]["fixture_identity"]
        for k in keys
    ):
        raise SystemExit("target or underlying fixture document mismatch between A and C")
    av = [a[k]["strict"] for k in keys]
    cv = [c[k]["strict"] for k in keys]
    diff = [y - x for x, y in zip(av, cv)]
    rng = random.Random(0)
    boot = []
    for _ in range(args.bootstrap):
        boot.append(sum(diff[rng.randrange(len(diff))] for _ in diff) / len(diff))
    boot.sort()
    b = sum(x == 1 and y == 0 for x, y in zip(av, cv))
    d = sum(x == 0 and y == 1 for x, y in zip(av, cv))
    n = b + d
    k = min(b, d)
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / (2**n)) if n else 1.0
    ext_a = sum(a[x]["extracted"] is not None for x in keys)
    ext_c = sum(c[x]["extracted"] is not None for x in keys)
    letter_equal = sum(a[x]["extracted"] == c[x]["extracted"] for x in keys)
    out = {
        "n_a": len(a),
        "n_c": len(c),
        "paired_n": len(keys),
        "a_only": len(only_a),
        "c_only": len(only_c),
        "a_strict_correct": sum(av),
        "c_strict_correct": sum(cv),
        "a_strict_accuracy": statistics.fmean(av),
        "c_strict_accuracy": statistics.fmean(cv),
        "c_minus_a_pp": 100 * statistics.fmean(diff),
        "paired_bootstrap_seed": 0,
        "paired_bootstrap_draws": args.bootstrap,
        "c_minus_a_95ci_pp": [
            100 * boot[int(0.025 * args.bootstrap)],
            100 * boot[int(0.975 * args.bootstrap)],
        ],
        "within_2pp_noninferiority": 100 * boot[int(0.025 * args.bootstrap)] > -2.0,
        "mcnemar_a_only_correct": b,
        "mcnemar_c_only_correct": d,
        "mcnemar_exact_two_sided_p": p,
        "a_extractable": ext_a,
        "c_extractable": ext_c,
        "paired_letter_equal": letter_equal,
        "paired_letter_changed": len(keys) - letter_equal,
        "a_only_extraction": sum(a[x]["extracted"] is not None and c[x]["extracted"] is None for x in keys),
        "c_only_extraction": sum(c[x]["extracted"] is not None and a[x]["extracted"] is None for x in keys),
        "fixture_documents_equal": all(a[x]["fixture_identity"] == c[x]["fixture_identity"] for x in keys),
        "a_strict_correct_but_c_wrong": [
            list(x) for x in keys if a[x]["strict"] == 1 and c[x]["strict"] == 0
        ],
        "c_strict_correct_but_a_wrong": [
            list(x) for x in keys if c[x]["strict"] == 1 and a[x]["strict"] == 0
        ],
    }
    pathlib.Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: v
                for k, v in out.items()
                if not k.endswith("_but_a_wrong") and not k.endswith("_but_c_wrong")
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
