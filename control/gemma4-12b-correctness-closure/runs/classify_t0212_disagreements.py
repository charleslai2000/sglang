#!/usr/bin/env python3
"""Classify official-route A/C strict disagreements against native C controls.

This is an offline join only. Native endpoint results are diagnostic and are not
used to overwrite official-route scores or infer the cause of individual output
changes.
"""

import argparse
import collections
import glob
import json
import pathlib


def load_official(root):
    out = {}
    for path in sorted(
        glob.glob(str(pathlib.Path(root) / "lm_eval/gemma4/samples_mmlu_pro_*.jsonl"))
    ):
        subject = (
            pathlib.Path(path)
            .name.split("samples_mmlu_pro_", 1)[1]
            .split("_2026", 1)[0]
        )
        if subject == "computer_science":
            subject = "computer"
        with open(path) as stream:
            for line in stream:
                sample = json.loads(line)
                key = f"{subject}:{int(sample['doc_id'])}"
                out[key] = sample
    return out


def native_map(path):
    rows = json.loads(pathlib.Path(path).read_text())["rows"]
    return {row["key"]: row for row in rows}


def official_category(sample):
    if sample["filtered_resps"][0] == "[invalid]":
        return "no_strict_regex_match"
    if sample["exact_match"] == 1:
        return "strict_correct"
    return "strict_wrong_letter"


def native_category(row):
    if row["official_regex_letter"] is None:
        return "no_regex_letter"
    return "target_letter" if row["official_strict_match"] else "wrong_letter"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", required=True)
    parser.add_argument("--c", required=True)
    parser.add_argument("--native-full", required=True)
    parser.add_argument("--native-truncated", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    a, c = load_official(args.a), load_official(args.c)
    full, truncated = native_map(args.native_full), native_map(args.native_truncated)
    keys = sorted(set(a) & set(c))
    if len(keys) != 840 or set(keys) != set(full) or set(keys) != set(truncated):
        raise SystemExit(
            f"key mismatch: official={len(keys)}, native-full={len(full)}, native-truncated={len(truncated)}"
        )

    disagreements = []
    for key in keys:
        if bool(a[key]["exact_match"]) == bool(c[key]["exact_match"]):
            continue
        target = str(c[key]["target"]).strip().upper()[:1]
        official_response = c[key]["resps"][0][0] or ""
        f, t = full[key], truncated[key]
        disagreements.append(
            {
                "key": key,
                "direction": "A_only_correct"
                if a[key]["exact_match"]
                else "C_only_correct",
                "target": target,
                "official_a_strict": bool(a[key]["exact_match"]),
                "official_c_strict": bool(c[key]["exact_match"]),
                "official_c_category": official_category(c[key]),
                "official_c_filtered": c[key]["filtered_resps"][0],
                "official_c_response_chars": len(official_response),
                "official_c_stop_and_budget": {
                    "until": c[key]["arguments"]["gen_args_0"]["arg_1"].get("until"),
                    "max_gen_toks": c[key]["arguments"]["gen_args_0"]["arg_1"].get(
                        "max_gen_toks"
                    ),
                },
                "native_full_c_category": native_category(f),
                "native_full_c_letter": f["official_regex_letter"],
                "native_full_c_generated_tokens": f["generated_token_count"],
                "native_full_c_finish": f["finish"].get("finish_reason"),
                "native_truncated_c_category": native_category(t),
                "native_truncated_c_letter": t["official_regex_letter"],
                "native_truncated_c_generated_tokens": t["generated_token_count"],
                "native_truncated_c_finish": t["finish"].get("finish_reason"),
            }
        )

    def counts(rows, field):
        return dict(sorted(collections.Counter(row[field] for row in rows).items()))

    by_direction = {}
    for direction in ("A_only_correct", "C_only_correct"):
        rows = [r for r in disagreements if r["direction"] == direction]
        by_direction[direction] = {
            "n": len(rows),
            "official_c_category": counts(rows, "official_c_category"),
            "native_full_c_category": counts(rows, "native_full_c_category"),
            "native_truncated_c_category": counts(rows, "native_truncated_c_category"),
            "official_c_vs_native_full": [
                {"official_c_strict": official, "native_full_target": native, "n": count}
                for (official, native), count in sorted(
                    collections.Counter(
                        (r["official_c_strict"], r["native_full_c_category"] == "target_letter")
                        for r in rows
                    ).items(),
                    key=str,
                )
            ],
            "official_c_vs_native_truncated": [
                {"official_c_strict": official, "native_truncated_target": native, "n": count}
                for (official, native), count in sorted(
                    collections.Counter(
                        (r["official_c_strict"], r["native_truncated_c_category"] == "target_letter")
                        for r in rows
                    ).items(),
                    key=str,
                )
            ],
            "native_full_finish_types": dict(
                sorted(
                    collections.Counter(
                        (r["native_full_c_finish"] or {}).get("type", "missing")
                        for r in rows
                    ).items()
                )
            ),
            "native_truncated_finish_types": dict(
                sorted(
                    collections.Counter(
                        (r["native_truncated_c_finish"] or {}).get("type", "missing")
                        for r in rows
                    ).items()
                )
            ),
        }
    result = {
        "scope": "offline joined strict disagreements from the contemporaneous official-route A/C replay; native full/truncated controls are diagnostic, non-equivalent endpoint runs",
        "n_official_a": len(a),
        "n_official_c": len(c),
        "n_paired": len(keys),
        "n_disagreements": len(disagreements),
        "by_direction": by_direction,
        "disagreements": disagreements,
    }
    pathlib.Path(args.output).write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n"
    )
    print(
        json.dumps({k: v for k, v in result.items() if k != "disagreements"}, indent=2)
    )


if __name__ == "__main__":
    main()
