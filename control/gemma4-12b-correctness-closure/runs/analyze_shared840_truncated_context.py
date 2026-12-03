#!/usr/bin/env python3
"""Summarize the bounded T021.2 shared-840 C left-truncated-context control."""

import argparse, collections, json, pathlib, re, statistics

p = argparse.ArgumentParser()
p.add_argument("--full-a", required=True)
p.add_argument("--full-c", required=True)
p.add_argument("--truncated-c", required=True)
p.add_argument("--cases", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
A = json.load(open(a.full_a))["rows"]
C = json.load(open(a.full_c))["rows"]
T = json.load(open(a.truncated_c))["rows"]
cases = json.load(open(a.cases))["cases"]
assert len(A) == len(C) == len(cases) == 840
idxA = {r["key"]: r for r in A}
idxC = {r["key"]: r for r in C}
idxT = {r["key"]: r for r in T}
ix = {r["key"]: r for r in cases}
assert len(idxT) == len(T) and set(idxT) <= set(ix)
for k, r in idxT.items():
    exp = ix[k]["prompt_ids_off"][-1023:]
    assert (
        r["prompt_ids"] == exp
        and r["original_prompt_tokens"] == len(ix[k]["prompt_ids_off"])
        and r["prompt_left_truncated_tokens"]
        == max(0, len(ix[k]["prompt_ids_off"]) - 1023)
    )
assert all(len(idxA[k]["prompt_ids"]) == len(idxC[k]["prompt_ids"]) for k in idxA)


def acc(rows):
    return (
        sum(r["official_regex_letter"] == r["target"] for r in rows) / len(rows)
        if rows
        else None
    )


def extract(rows):
    return sum(r["official_regex_letter"] is not None for r in rows)


def correct(rows):
    return sum(r["official_regex_letter"] == r["target"] for r in rows)


def cats(rows):
    return dict(
        collections.Counter(
            "length"
            if r["finish"].get("finish_reason") in ("length", "limit")
            or r["generated_token_count"] >= r["budget"]
            else str(r["finish"].get("finish_reason"))
            for r in rows
        )
    )


pairs = []
for k, t in idxT.items():
    f = idxC[k]
    aa = idxA[k]
    pairs.append(
        {
            "key": k,
            "subject": t["subject"],
            "target": t["target"],
            "A_full_letter": aa["official_regex_letter"],
            "C_full_letter": f["official_regex_letter"],
            "C_truncated_letter": t["official_regex_letter"],
            "A_full_correct": aa["official_regex_letter"] == aa["target"],
            "C_full_correct": f["official_regex_letter"] == f["target"],
            "C_truncated_correct": t["official_regex_letter"] == t["target"],
            "C_full_tokens": f["generated_token_count"],
            "C_truncated_tokens": t["generated_token_count"],
            "C_full_finish": f["finish"],
            "C_truncated_finish": t["finish"],
            "answer_changed": f["official_regex_letter"] != t["official_regex_letter"],
            "target_status_changed": (f["official_regex_letter"] == f["target"])
            != (t["official_regex_letter"] == t["target"]),
        }
    )
summary = {
    "protocol": {
        "control": "C OFF/4096, greedy, frozen production FP8 E5M2 + L1, last 1023 IDs of exact full prompts, stop strings Question: and <eos>, unchanged official regex",
        "sampling": "deterministic native /generate temperature=0 greedy",
        "case_fixture_sha256": __import__("hashlib").sha256(pathlib.Path(a.cases).read_bytes()).hexdigest(),
        "full_A_result_sha256": __import__("hashlib").sha256(pathlib.Path(a.full_a).read_bytes()).hexdigest(),
        "full_C_result_sha256": __import__("hashlib").sha256(pathlib.Path(a.full_c).read_bytes()).hexdigest(),
        "truncated_C_result_sha256": __import__("hashlib").sha256(pathlib.Path(a.truncated_c).read_bytes()).hexdigest(),
        "n_completed": len(T),
        "n_expected": 840,
        "all_truncated_prompt_ids_verified": True,
        "truncated_prompt_length_distribution": {
            "min": min(len(r["prompt_ids"]) for r in T),
            "median": statistics.median(len(r["prompt_ids"]) for r in T),
            "max": max(len(r["prompt_ids"]) for r in T),
        },
        "original_prompt_ids_dropped": sum(
            r["prompt_left_truncated_tokens"] for r in T
        ),
        "prompt_lengths_over_1023": sum(len(r["prompt_ids_off"]) > 1023 for r in cases),
        "prompt_lengths_over_3071": sum(len(r["prompt_ids_off"]) > 3071 for r in cases),
    },
    "completed_subset": {
        "A_full_n": len(T),
        "A_full_correct": correct([idxA[k] for k in idxT]),
        "C_full_correct": correct([idxC[k] for k in idxT]),
        "C_truncated_correct": correct(T),
        "A_full_accuracy": acc([idxA[k] for k in idxT]),
        "C_full_accuracy": acc([idxC[k] for k in idxT]),
        "C_truncated_accuracy": acc(T),
        "A_full_extractable": extract([idxA[k] for k in idxT]),
        "C_full_extractable": extract([idxC[k] for k in idxT]),
        "C_truncated_extractable": extract(T),
        "A_full_finish": cats([idxA[k] for k in idxT]),
        "C_full_finish": cats([idxC[k] for k in idxT]),
        "C_truncated_finish": cats(T),
        "paired_C_full_vs_truncated_answer_changed": sum(
            x["answer_changed"] for x in pairs
        ),
        "paired_C_full_vs_truncated_target_status_changed": sum(
            x["target_status_changed"] for x in pairs
        ),
    },
    "pairs": pairs,
    "limitation": "This is a native /generate prompt-context ablation on the complete shared-840 fixture, not a reconstruction of original lm-eval chat-vs-completions transport or full sampling/service protocol. Treat the paired effect as the impact of the tested context change under this native configuration; token-path changes mediate outcomes."
}
original136 = {k for k, v in ix.items() if v.get("strict_pair") == [True, False]}
missing = original136 - set(idxT)
audit = json.load(open("/data/sglang-hicache/gemma4-12b/runs/t0212/shared840-extraction-cross-tab.json"))
original136 = {k for k, v in audit["items"].items() if v["strict_pair"] == [True, False] and v["C"]["terminal_letter"] is None}
assert len(original136) == 136
summary["original136_subset"] = {
    "n_expected": 136,
    "n_completed": len(set(idxT) & original136),
    "n_unfinished": len(original136 - set(idxT)),
    "A_full_correct": correct([idxA[k] for k in original136]),
    "C_full_correct": correct([idxC[k] for k in original136]),
    "C_truncated_correct": correct([idxT[k] for k in original136]),
    "C_full_extractable": extract([idxC[k] for k in original136]),
    "C_truncated_extractable": extract([idxT[k] for k in original136]),
    "C_full_finish": cats([idxC[k] for k in original136]),
    "C_truncated_finish": cats([idxT[k] for k in original136]),
}
pathlib.Path(a.out).write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k: v for k, v in summary.items() if k != "pairs"}, indent=2))
