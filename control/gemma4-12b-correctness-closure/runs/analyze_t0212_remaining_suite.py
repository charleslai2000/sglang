#!/usr/bin/env python3
"""Auditable three-arm paired analysis for the authorized T021.2 remainder."""

import collections, glob, json, math, pathlib, random, statistics

DATA = pathlib.Path(
    "/data/sglang-hicache/gemma4-12b/runs/t0212/expansion-20261203/remaining-suite-r1"
)
OUT = DATA / "final-analysis.json"
REPORT = DATA / "final-analysis-tables.md"
ARMS = ("a", "b", "c")
TASKS = {
    "mmlu_pro": ("exact_match", "MMLU-Pro strict custom-extract"),
    "gpqa_diamond_cot_zeroshot": (
        "exact_match",
        "GPQA Diamond strict flexible-extract",
    ),
    "ifeval": ("prompt_level_strict_acc", "IFEval prompt-level strict"),
}


def result_path(arm, task):
    candidates = sorted((DATA / arm / "lm-eval").glob(f"**/results_*.json"))
    matches = []
    for p in candidates:
        d = json.loads(p.read_text())["results"]
        if task in d or (
            task == "mmlu_pro" and any(k.startswith("mmlu_pro_") for k in d)
        ):
            matches.append(p)
    if arm == "a":
        # A's first short run had invalid RULER requests; use the later valid long2 run.
        matches = [p for p in matches if "08-" in p.name]
    assert len(matches) == 1, (arm, task, [str(x) for x in matches])
    return matches[0]


def load_lm(arm, task):
    rp = result_path(arm, task)
    results = json.loads(rp.read_text())["results"]
    if task == "mmlu_pro":
        expected = {}
        for name, block in results.items():
            if name.startswith("mmlu_pro_") and "sample_len" in block:
                assert block["sample_len"] == 60
                expected[name] = round(block["exact_match,custom-extract"] * 60)
        assert len(expected) == 14, (arm, expected.keys())
    else:
        key = TASKS[task][0]
        block = results[task]
        assert block["sample_len"] == (198 if task.startswith("gpqa") else 541)
        expected = (
            round(block["exact_match,flexible-extract"] * 198)
            if task.startswith("gpqa")
            else round(block["prompt_level_strict_acc,none"] * 541)
        )

    # lm_eval's GPQA output contains two consecutive records per doc (the first
    # is pre-filter and scores 0, the second is the filtered/scored record).
    # Parse the concatenated stream safely and select the last record per ID.
    items = {}
    if task == "mmlu_pro":
        for name in results:
            if not name.startswith("mmlu_pro_") or "sample_len" not in results[name]:
                continue
            files = sorted((DATA / arm / "lm-eval").glob(f"**/samples_{name}_*.jsonl"))
            files = [p for p in files if rp.stem.removeprefix("results_") in p.name]
            assert len(files) == 1, (arm, name, rp, files)
            for line in files[0].read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    items[(name, row["doc_id"])] = float(row["exact_match"])
        for name, total in expected.items():
            assert sum(v for (t, _), v in items.items() if t == name) == total, (
                arm,
                name,
                total,
            )
    elif task.startswith("gpqa"):
        p = next((DATA / arm / "lm-eval").glob(f"**/samples_{task}_*.jsonl"))
        stream = p.read_text()
        dec = json.JSONDecoder()
        pos = 0
        rows = []
        while pos < len(stream):
            while pos < len(stream) and stream[pos].isspace():
                pos += 1
            if pos == len(stream):
                break
            row, pos = dec.raw_decode(stream, pos)
            rows.append(row)
        grouped = collections.defaultdict(list)
        for row in rows:
            grouped[row["doc_id"]].append(row)
        assert len(grouped) == 198 and all(len(v) == 2 for v in grouped.values()), (
            arm,
            len(rows),
            len(grouped),
        )
        for doc, pair in grouped.items():
            assert (
                pair[0]["prompt_hash"] == pair[1]["prompt_hash"]
                and pair[0]["doc_hash"] == pair[1]["doc_hash"]
            )
            assert pair[1]["exact_match"] in (0.0, 1.0)
            items[doc] = float(pair[1]["exact_match"])
        assert sum(items.values()) == expected, (arm, sum(items.values()), expected)
    else:
        files = sorted((DATA / arm / "lm-eval").glob(f"**/samples_{task}_*.jsonl"))
        files = [p for p in files if rp.stem.removeprefix("results_") in p.name]
        assert len(files) == 1, (arm, task, rp, files)
        for line in files[0].read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                items[row["doc_id"]] = float(row["prompt_level_strict_acc"])
        assert len(items) == 541 and sum(items.values()) == expected, (
            arm,
            len(items),
            sum(items.values()),
            expected,
        )
    assert len(items) == (
        840 if task == "mmlu_pro" else 198 if task.startswith("gpqa") else 541
    )
    return items, expected, rp


def ci(a, b, reps=30000, seed=0):
    keys = sorted(set(a) & set(b))
    assert len(keys) > 0
    d = [b[k] - a[k] for k in keys]
    rng = random.Random(seed)
    vals = []
    n = len(d)
    for _ in range(reps):
        vals.append(sum(d[rng.randrange(n)] for _ in range(n)) / n)
    vals.sort()
    return (
        statistics.fmean(d),
        vals[int(0.025 * reps)],
        vals[int(0.975 * reps)],
        len(keys),
    )


def add_binary(task, title, allitems, scores, lines):
    lines.extend([f"### {title}", ""])
    if task == "truthfulqa_mc2":
        lines.extend(["| Arm | Mean MC2 score | n |", "|---|---:|---:|"])
        for arm in ARMS:
            d = allitems[arm][task]
            lines.append(f"| {arm.upper()} | {statistics.fmean(d.values()):.4f} | {len(d)} |")
    else:
        lines.extend(["| Arm | Correct / n | Accuracy |", "|---|---:|---:|"])
        for arm in ARMS:
            d = allitems[arm][task]
            lines.append(
                f"| {arm.upper()} | {sum(d.values()):.0f} / {len(d)} | {statistics.fmean(d.values()):.4%} |"
            )
    lines.extend(
        [
            "",
            "| Pair (second − first) | Δ pp | Paired bootstrap 95% CI (pp) | n |",
            "|---|---:|---:|---:|",
        ]
    )
    for x, y in [("a", "b"), ("a", "c"), ("b", "c")]:
        m, lo, hi, n = ci(allitems[x][task], allitems[y][task])
        lines.append(
            f"| {x.upper()}–{y.upper()} | {100 * m:+.3f} | [{100 * lo:+.3f}, {100 * hi:+.3f}] | {n} |"
        )
    lines.append("")


def main():
    allitems = {a: {} for a in ARMS}
    provenance = {}
    lines = [
        "# T021.2 Remaining Suite — Paired Analysis",
        "",
        "Analysis uses only authorized completed artifacts under `remaining-suite-r1`; no outputs were regenerated. Paired bootstrap: 30,000 item-level paired resamples, Python `random.Random` seed 0, percentile 95% interval. This is descriptive benchmark comparison, not equivalence certification.",
        "",
    ]
    for task in TASKS:
        for arm in ARMS:
            items, score, rp = load_lm(arm, task)
            allitems[arm][task] = items
            provenance.setdefault(task, {})[arm] = {
                "result": str(rp),
                "official_correct": score,
                "paired_records": len(items),
            }
        add_binary(task, TASKS[task][1], allitems, None, lines)

    # MC2 continuous per-question score; verify aggregate count/mean and case identity.
    task = "truthfulqa_mc2"
    for arm in ARMS:
        d = json.loads((DATA / arm / "mc2.json").read_text())
        rows = {r["index"]: r["mc2"] for r in d["rows"] if r["mc2"] is not None}
        assert (
            len(rows) == 817
            and d["n"] == 817
            and abs(statistics.fmean(rows.values()) - d["acc"]) < 1e-12
        )
        allitems[arm][task] = rows
        provenance.setdefault(task, {})[arm] = {
            "result": str(DATA / arm / "mc2.json"),
            "n": len(rows),
            "mean": d["acc"],
        }
    add_binary(
        task, "TruthfulQA MC2 score (per-question continuous)", allitems, None, lines
    )

    # RULER paired cells: use exact frozen cell names, 40 ordered examples each.
    ruler = json.loads((DATA / "ruler-scores.json").read_text())
    keys = [
        f"{t}@{L}"
        for t in ("niah_single_1", "niah_multiquery", "vt")
        for L in (8192, 16384, 30720)
    ]
    for key in keys:
        assert all(
            key in ruler
            and a in ruler[key]
            and ruler[key][a]["n"] == 40
            and ruler[key][a]["errors"] == 0
            for a in ARMS
        ), key
        per = {}
        for a in ARMS:
            c = ruler[key][a]
            per[a] = {i: statistics.fmean(f) for i, f in enumerate(c["per_item"])}
            assert len(per[a]) == 40
        for x, y in [("a", "b"), ("a", "c"), ("b", "c")]:
            assert len(set(per[x]) & set(per[y])) == 40
        lines.append(
            f"- **{key}**: "
            + "; ".join(f"{a.upper()} {ruler[key][a]['score']:.4f}" for a in ARMS)
            + f"; request errors 0/40 each."
        )
        provenance.setdefault("ruler", {})[key] = {
            a: {"score": ruler[key][a]["score"], "n": 40, "errors": 0} for a in ARMS
        }
        for a in ARMS:
            allitems[a].setdefault("ruler", {}).update(
                {f"{key}#{i}": v for i, v in per[a].items()}
            )
    allr = {a: allitems[a]["ruler"] for a in ARMS}
    lines.extend(
        [
            "",
            "### RULER pooled nine-cell item score",
            "",
            "| Arm | Item score | n |",
            "|---|---:|---:|",
        ]
    )
    for a in ARMS:
        lines.append(
            f"| {a.upper()} | {statistics.fmean(allr[a].values()):.4f} | {len(allr[a])} |"
        )
    lines.extend(
        [
            "",
            "| Pair | Δ pp | Paired bootstrap 95% CI (pp) | n |",
            "|---|---:|---:|---:|",
        ]
    )
    for x, y in [("a", "b"), ("a", "c"), ("b", "c")]:
        m, lo, hi, n = ci(allr[x], allr[y])
        lines.append(
            f"| {x.upper()}–{y.upper()} | {100 * m:+.3f} | [{100 * lo:+.3f}, {100 * hi:+.3f}] | {n} |"
        )
    lines.extend(
        [
            "",
            "### Scope and limitations",
            "",
            "- Nine prespecified paired RULER cells only (360 prompts per arm); no additional RULER families or c32 task were run for C.",
            "- The valid A MMLU-Pro/GPQA/IFEval files are the later `long2` attempt; earlier A short-context RULER failures and duplicate benchmark attempts are retained but excluded. A GPQA has two serialized sample records per document: analyzer selects the later filtered record and confirms its sum exactly equals that run’s aggregate result. B/C GPQA use the same structure and validation.",
            "- A/B outputs are reused as instructed; C is the authorized run. Reported intervals describe paired test items and are not equivalence or non-inferiority gates unless a predeclared threshold applies.",
            "- The old A/B-only interim table is superseded for interpretation by this complete A/B/C analysis; raw attempts remain untouched.",
            "",
        ]
    )
    REPORT.write_text("\n".join(lines))
    OUT.write_text(
        json.dumps(
            {
                "bootstrap": {
                    "replicates": 30000,
                    "seed": 0,
                    "method": "paired item resampling, percentile CI",
                },
                "provenance": provenance,
                "scores": {
                    a: {
                        t: {
                            "n": len(d),
                            "mean": statistics.fmean(d.values()),
                            "sum": sum(d.values()),
                        }
                        for t, d in allitems[a].items()
                        if t != "ruler"
                    }
                    for a in ARMS
                },
                "ruler_cells": keys,
            },
            indent=2,
        )
        + "\n"
    )
    print(REPORT.read_text())
    print("JSON:", OUT)


if __name__ == "__main__":
    main()
