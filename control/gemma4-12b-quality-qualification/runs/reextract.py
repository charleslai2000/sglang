#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T021 — does the MMLU-Pro gap come from extraction or from knowledge?

lm_eval's MMLU-Pro filter (`custom-extract`) only accepts the exact phrase
"the answer is (X)". The three arms answer the same questions correctly but
phrase the last line differently ("Answer: B", "**Answer: B. ...**"), and the
strict filter scores those as wrong. This script re-extracts the same
generations with a permissive rule that is applied identically to every arm, so
the two effects can be separated instead of argued about.

    reextract.py [--task mmlu_pro]

Writes <DATA>/reextract.json and prints a per-arm table.
"""

import argparse
import collections
import glob
import json
import pathlib
import re
import statistics

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t021")
ARMS = ["a", "b", "c"]

# "the answer is (B)", "answer is B", "Answer: B", "**(B)**", "(B)" at the very end
PATTERNS = [
    re.compile(r"answer\s+is\s*\(?\s*([A-J])\s*\)?", re.IGNORECASE),
    re.compile(r"\banswer\s*[:\-]\s*\**\s*\(?\s*([A-J])\b", re.IGNORECASE),
    re.compile(r"\(\s*([A-J])\s*\)\s*[.\s]*$"),
    re.compile(r"\b([A-J])\s*\)?\s*[.\s]*$"),
]


def permissive(text):
    for pat in PATTERNS:
        found = pat.findall(text or "")
        if found:
            return found[-1].upper()
    return None


def load(arm, task):
    per_item = {}
    files = sorted(
        glob.glob(
            str(DATA / arm / "lm-eval" / "**" / f"samples_{task}_*.jsonl"),
            recursive=True,
        )
    )
    for f in files:
        subject = pathlib.Path(f).name.split("samples_")[1].rsplit("_2026", 1)[0]
        with open(f) as fh:
            for line in fh:
                if not line.strip():
                    continue
                s = json.loads(line)
                resp = s["resps"][0][0] if s.get("resps") else ""
                per_item[(subject, s["doc_id"])] = {
                    "strict": float(s.get("exact_match") or 0.0),
                    "filtered": (s.get("filtered_resps") or [None])[0],
                    "permissive": permissive(resp),
                    "target": str(s["target"]).strip().upper()[:1],
                    "resp_len": len(resp),
                }
    return per_item


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="mmlu_pro")
    args = ap.parse_args()

    data = {arm: load(arm, args.task) for arm in ARMS}
    out = {}
    print(
        f"| arm | items | strict (lm_eval) | permissive | strict invalid | "
        f"ends with 'the answer is (X)' | mean resp chars |"
    )
    print("|---|---|---|---|---|---|---|")
    for arm in ARMS:
        items = data[arm]
        if not items:
            continue
        n = len(items)
        strict = statistics.fmean(v["strict"] for v in items.values())
        perm = statistics.fmean(
            1.0 if v["permissive"] == v["target"] else 0.0 for v in items.values()
        )
        invalid = sum(1 for v in items.values() if v["filtered"] == "[invalid]") / n
        exact_phrase = (
            sum(
                1
                for v in items.values()
                if v["permissive"] == v["target"] and v["strict"] == 1.0
            )
            / n
        )
        chars = statistics.fmean(v["resp_len"] for v in items.values())
        out[arm] = {
            "n": n,
            "strict": strict,
            "permissive": perm,
            "invalid_frac": invalid,
            "strict_agrees": exact_phrase,
            "mean_chars": chars,
        }
        print(
            f"| {arm} | {n} | {strict:.4f} | {perm:.4f} | {invalid:.3f} | "
            f"{exact_phrase:.3f} | {chars:.0f} |"
        )

    # paired strict/permissive on the shared items
    print()
    print("| pair | items | strict diff | permissive diff |")
    print("|---|---|---|---|")
    for a, c in (("b", "c"), ("a", "b"), ("a", "c")):
        if not data[a] or not data[c]:
            continue
        keys = sorted(set(data[a]) & set(data[c]))
        sa = statistics.fmean(data[a][k]["strict"] for k in keys)
        sc = statistics.fmean(data[c][k]["strict"] for k in keys)
        pa = statistics.fmean(
            1.0 if data[a][k]["permissive"] == data[a][k]["target"] else 0.0
            for k in keys
        )
        pc = statistics.fmean(
            1.0 if data[c][k]["permissive"] == data[c][k]["target"] else 0.0
            for k in keys
        )
        print(f"| {a}->{c} | {len(keys)} | {sc - sa:+.4f} | {pc - pa:+.4f} |")
        out[f"{a}->{c}"] = {"n": len(keys), "strict": sc - sa, "permissive": pc - pa}

    # where the permissive rule differs from strict, what did the model say?
    examples = collections.Counter()
    for arm in ARMS:
        for v in data[arm].values():
            if v["strict"] != 1.0 and v["permissive"] == v["target"]:
                examples[arm] += 1
    print()
    print(
        "items the strict filter scored 0 although the permissive rule agrees:",
        dict(examples),
    )

    (DATA / "reextract.json").write_text(json.dumps(out, indent=1))
    print("->", DATA / "reextract.json")


if __name__ == "__main__":
    main()
