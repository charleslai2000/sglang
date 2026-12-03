#!/usr/bin/env python3
"""Freeze the seed-20261203 MMLU-Pro expansion, excluding all shared-840 rows."""

import hashlib
import json
import pathlib
import random
import sys

from datasets import load_dataset

ROOT = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t0212")
OUT = pathlib.Path(sys.argv[1])
SUBJECTS = [
    "biology",
    "business",
    "chemistry",
    "computer science",
    "economics",
    "engineering",
    "health",
    "history",
    "law",
    "math",
    "other",
    "philosophy",
    "physics",
    "psychology",
]
SEED = 20261203


def samples(arm):
    root = ROOT / f"protocol-corrected-official-pair-{arm}/lm_eval/gemma4"
    data = {}
    for f in root.glob("samples_mmlu_pro_*.jsonl"):
        for line in f.open():
            row = json.loads(line)
            doc = row["doc"]
            data.setdefault(doc["category"], {})[str(doc["question_id"])] = row
    return data


def main():
    ds = load_dataset("TIGER-Lab/MMLU-Pro", split="test")
    ds_fp = ds._fingerprint
    a = samples("a")
    c = samples("c")
    shared_ids = {}
    demos = {}
    for subject in SUBJECTS:
        ai, ci = set(a[subject]), set(c[subject])
        if ai != ci or len(ai) != 60:
            raise SystemExit(
                f"shared-840 exclusion mismatch {subject}: A={len(ai)} C={len(ci)}"
            )
        shared_ids[subject] = ai
        row = a[subject][sorted(ai)[0]]
        msg = json.loads(row["arguments"]["gen_args_0"]["arg_0"][0])
        if len(msg) < 2 or msg[-1]["role"] != "user":
            raise SystemExit(
                f"cannot recover official 5-shot chat prefix for {subject}"
            )
        demos[subject] = msg[:-1]

    rows_by_subject = {s: [] for s in SUBJECTS}
    for idx, doc in enumerate(ds):
        subj = doc["category"].lower().replace("_", " ")
        if subj in rows_by_subject:
            rows_by_subject[subj].append((idx, doc))
    rng = random.Random(SEED)
    cases = []
    sample_ids = {}
    for subject in SUBJECTS:
        candidates = [
            (i, d)
            for i, d in rows_by_subject[subject]
            if str(d["question_id"]) not in shared_ids[subject]
        ]
        if len(candidates) < 300:
            raise SystemExit(f"not enough unused rows for {subject}: {len(candidates)}")
        chosen = rng.sample(candidates, 300)
        sample_ids[subject] = sorted(str(d["question_id"]) for _, d in chosen)
        for source_index, doc in chosen:
            opts = list(doc["options"])
            if len(opts) > 10:
                raise SystemExit(f"more than 10 options {subject}:{doc['question_id']}")
            padded = opts + ["N/A"] * (10 - len(opts))
            text = "Question:\n" + doc["question"] + "\nOptions:\n"
            text += "\n".join(f"{chr(65 + i)}. {opt}" for i, opt in enumerate(padded))
            text += "\nAnswer: Let's think step by step."
            messages = demos[subject] + [{"role": "user", "content": text}]
            target = str(doc["answer"]).strip().upper()
            if len(target) != 1 or target not in "ABCDEFGHIJ":
                raise SystemExit(
                    f"invalid target {subject}:{doc['question_id']} {target!r}"
                )
            cases.append(
                {
                    "key": [subject, int(source_index)],
                    "question_id": str(doc["question_id"]),
                    "source_index": int(source_index),
                    "doc": doc,
                    "messages": messages,
                    "target": target,
                }
            )
    cases.sort(key=lambda x: (x["key"][0], x["key"][1]))
    counts = {s: sum(x["key"][0] == s for x in cases) for s in SUBJECTS}
    if len(cases) != 4200 or any(n != 300 for n in counts.values()):
        raise SystemExit(f"bad counts n={len(cases)} {counts}")
    fixture = {
        "metadata": {
            "dataset": "TIGER-Lab/MMLU-Pro",
            "split": "test",
            "dataset_fingerprint": ds_fp,
            "cached_arrow_sha256": hashlib.sha256(
                pathlib.Path(
                    "/home/ubuntu/.cache/huggingface/datasets/TIGER-Lab___mmlu-pro/default/0.0.0/"
                    "b189ec765aa7ed75c8acfea42df31fdae71f97be/mmlu-pro-test.arrow"
                ).read_bytes()
            ).hexdigest(),
            "seed": SEED,
            "sample_rule": "independent random sample of 300 per subject from test rows after excluding shared-840 by question_id; no A/C outcome access",
            "subject_counts": counts,
            "shared840_excluded_per_subject": {s: 60 for s in SUBJECTS},
            "excluded_question_ids": {
                s: sorted(shared_ids[s], key=int) for s in SUBJECTS
            },
            "sampled_question_ids": sample_ids,
            "fewshot_prefix_source": "saved official A chat history per subject, first shared case; reuse only the system+five demonstration turns and replace query with the selected test document",
            "fixture_key_sha256": hashlib.sha256(
                json.dumps(
                    [[x["key"][0], x["question_id"]] for x in cases],
                    separators=(",", ":"),
                ).encode()
            ).hexdigest(),
        },
        "cases": cases,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    fixture_path = OUT / "frozen-fixture.json"
    if fixture_path.exists():
        raise SystemExit(f"refusing to overwrite frozen fixture: {fixture_path}")
    fixture_path.write_text(json.dumps(fixture, ensure_ascii=False, indent=2) + "\n")
    protocol = """# Frozen confirmatory analysis protocol\n\nPopulation: the 4,200 frozen, previously unseen MMLU-Pro test questions in `frozen-fixture.json` (300 per each of 14 subjects). Shared-840 cases are excluded. Primary endpoint: official strict binary exact-match using case-sensitive regex `answer is \\(?([ABCDEFGHIJ])\\)?`. For each item, subtract A correctness from C correctness. Compute one mean paired difference per subject; primary estimate is the unweighted mean of the 14 subject means. Bootstrap 30,000 replicates using `numpy.random.default_rng(0)`, resampling 300 paired rows with replacement independently within each subject and averaging subject means. CI is percentile [2.5,97.5] in percentage points. Non-inferiority passes only when the unrounded lower endpoint is strictly greater than -2.00 pp. The prior shared-840 is not pooled into the estimand. Report discordant pairs and per-subject accuracy/difference. Freeze before any new generation request.\n\nGeneration: same frozen A/C run configuration as T021.2 unified common-chat comparison; separate live engine template rendering/tokenization audit per arm, thinking OFF, 8 workers, greedy temperature=0, seed=0, max_tokens=1024, stop `Question:`, unchanged prompts, and official strict scorer.\n"""
    (OUT / "analysis-protocol.md").write_text(protocol)
    (OUT / "fixture.sha256").write_text(
        hashlib.sha256(fixture_path.read_bytes()).hexdigest()
        + "  frozen-fixture.json\n"
    )
    (OUT / "protocol.sha256").write_text(
        hashlib.sha256((OUT / "analysis-protocol.md").read_bytes()).hexdigest()
        + "  analysis-protocol.md\n"
    )
    print(
        json.dumps(
            {
                "n": len(cases),
                "counts": counts,
                "dataset_fingerprint": ds_fp,
                "fixture_key_sha256": fixture["metadata"]["fixture_key_sha256"],
                "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
