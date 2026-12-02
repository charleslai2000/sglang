#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T021 — paired analysis of the three arms.

For every dataset: the per-arm score, the paired per-item differences with a
bootstrap confidence interval, and (for binary metrics) McNemar's exact test on
the discordant pairs. Everything is computed from per-item records so that the
interval reflects the actual pairing rather than two independent estimates.

    analyze.py [--out report-tables.md]

Reads:
  <DATA>/<arm>/lm-eval/*/results_*.json + samples_*.jsonl   (lm_eval tasks)
  <DATA>/ruler-scores.json                                  (RULER)
  <DATA>/<arm>/mc2.json                                     (TruthfulQA MC2)
  <DATA>/<arm>/c32-regression.json                          (c32 regression)
"""

import argparse
import glob
import json
import pathlib
import random
import statistics
import sys
from math import comb

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t021")
ARMS = ["a", "b", "c"]
ARM_NAME = {
    "a": "A llama.cpp FP16-KV",
    "b": "B stock SGLang FP8-KV",
    "c": "C frozen L1 SGLang FP8-KV",
}

# task -> (metric key, description)
TASKS = {
    "mmlu_pro": (
        "exact_match,flexible-extract",
        "MMLU-Pro (25 % of every subject, 5-shot)",
    ),
    "gpqa_diamond_cot_zeroshot": (
        "exact_match,flexible-extract",
        "GPQA Diamond 0-shot CoT",
    ),
    "ifeval": ("prompt_level_strict_acc,none", "IFEval prompt-level strict"),
    "truthfulqa_mc2": ("acc,none", "TruthfulQA MC2"),
    "ruler": ("score", "RULER (5 subsets x 3 lengths)"),
    "ruler_all": ("score", "RULER paired prespecified cells"),
}


def load_lm(arm):
    """{task: {doc_id: metric_value}} plus the aggregate scores lm_eval reported."""
    per_item, agg = {}, {}
    for path in sorted(
        glob.glob(str(DATA / arm / "lm-eval" / "**" / "results_*.json"), recursive=True)
    ):
        res = json.loads(pathlib.Path(path).read_text())["results"]
        for task, block in res.items():
            key = None
            for cand in (
                "exact_match,flexible-extract",
                "exact_match,strict-match",
                "prompt_level_strict_acc,none",
                "inst_level_strict_acc,none",
                "acc,none",
            ):
                if cand in block:
                    key = cand
                    break
            if (
                key is None
                or key.startswith("prompt_level") is False
                and "ifeval" in task
            ):
                pass
            if task not in agg:
                agg[task] = block
            samples = sorted(
                glob.glob(
                    str(DATA / arm / "lm-eval" / "**" / f"samples_{task}_*.jsonl"),
                    recursive=True,
                )
            )
            if not samples:
                continue
            items = {}
            with open(samples[-1]) as f:
                for line in f:
                    if not line.strip():
                        continue
                    s = json.loads(line)
                    val = None
                    for k in (
                        "exact_match",
                        "exact_match,flexible-extract",
                        "exact_match,strict-match",
                        "prompt_level_strict_acc",
                        "inst_level_strict_acc",
                        "acc",
                    ):
                        if k in s:
                            val = s[k]
                            break
                    if val is not None:
                        items[s["doc_id"]] = float(val)
            per_item[task] = items
    # mmlu_pro is a group of subjects: merge them
    if any(t.startswith("mmlu_pro_") for t in per_item):
        merged, agg_all = {}, {}
        for t, items in per_item.items():
            if t.startswith("mmlu_pro_"):
                for k, v in items.items():
                    merged[(t, k)] = v
        if merged:
            per_item["mmlu_pro"] = merged
        vals = [
            v
            for t, b in agg.items()
            if t.startswith("mmlu_pro_")
            for k, v in b.items()
            if k == "exact_match,flexible-extract"
        ]
        if vals:
            agg_all["mmlu_pro"] = {
                "exact_match,flexible-extract": sum(vals) / len(vals)
            }
            agg.update(agg_all)
    return per_item, agg


def boot_ci(a_items, c_items, n=4000, seed=0):
    """Paired bootstrap over shared items: mean(c) - mean(a)."""
    keys = sorted(set(a_items) & set(c_items))
    if not keys:
        return None
    rng = random.Random(seed)
    diffs = []
    for _ in range(n):
        sample = [keys[rng.randrange(len(keys))] for _ in keys]
        diffs.append(
            sum(c_items[k] for k in sample) / len(sample)
            - sum(a_items[k] for k in sample) / len(sample)
        )
    diffs.sort()
    lo = diffs[int(0.025 * n)]
    hi = diffs[int(0.975 * n)]
    return lo, hi, len(keys)


def mcnemar(a_items, c_items):
    keys = sorted(set(a_items) & set(c_items))
    b = sum(1 for k in keys if a_items[k] == 1 and c_items[k] == 0)
    c = sum(1 for k in keys if a_items[k] == 0 and c_items[k] == 1)
    n = b + c
    if n == 0:
        return 0, 0, 1.0
    k = min(b, c)
    p = 2 * sum(comb(n, i) for i in range(k + 1)) / (2**n)
    return b, c, min(1.0, p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DATA / "analysis-tables.md"))
    args = ap.parse_args()

    per_item, agg = {}, {}
    for arm in ARMS:
        per_item[arm], agg[arm] = load_lm(arm)

    # RULER per (task, length). Keep the aggregate paired comparison to the
    # prespecified three tasks × three lengths, and only when all arms have
    # that cell; never mix different cell sets into a nominally paired mean.
    ruler_path = DATA / "ruler-scores.json"
    ruler_all = json.loads(ruler_path.read_text()) if ruler_path.exists() else {}
    ruler = {k: v for k, v in ruler_all.items() if k.startswith(
        ("niah_single_1@", "niah_multiquery@", "vt@")
    )}
    paired_ruler = {
        k: v for k, v in ruler.items()
        if all(a in v and v[a].get("n") == 40 for a in ARMS)
    }
    for key, cell in ruler.items():
        for arm, payload in cell.items():
            flat = {
                i: statistics.fmean(flags)
                for i, flags in enumerate(payload["per_item"])
            }
            per_item[arm].setdefault("ruler", {}).update(
                {f"{key}#{i}": v for i, v in flat.items()}
            )
            if key in paired_ruler:
                per_item[arm].setdefault("ruler_all", {}).update(
                    {f"{key}#{i}": v for i, v in flat.items()}
                )

    # MC2 per item
    for arm in ARMS:
        p = DATA / arm / "mc2.json"
        if p.exists():
            d = json.loads(p.read_text())
            per_item[arm]["truthfulqa_mc2"] = {
                r["index"]: r["mc2"] for r in d["rows"] if r["mc2"] is not None
            }

    lines = [
        "## Scores",
        "",
        "| dataset | A llama.cpp FP16 | B stock SGLang FP8 | C frozen L1 FP8 |",
        "|---|---|---|---|",
    ]
    detail = []
    for task in [
        "mmlu_pro",
        "gpqa_diamond_cot_zeroshot",
        "ifeval",
        "truthfulqa_mc2",
        "ruler_all",
    ]:
        row = [task]
        for arm in ARMS:
            items = per_item[arm].get(task, {})
            row.append(
                f"{statistics.fmean(items.values()):.4f} (n={len(items)})"
                if items
                else "-"
            )
        lines.append("| " + " | ".join(row) + " |")

    lines += [
        "",
        "## Paired comparisons",
        "",
        "| dataset | pair | mean diff | 95 % CI | paired n | discordant (1st correct only / 2nd only) | McNemar p |",
        "|---|---|---|---|---|---|---|",
    ]
    for task in [
        "mmlu_pro",
        "gpqa_diamond_cot_zeroshot",
        "ifeval",
        "truthfulqa_mc2",
        "ruler_all",
    ]:
        for a, c in (("b", "c"), ("a", "b"), ("a", "c")):
            ia, ic = per_item[a].get(task, {}), per_item[c].get(task, {})
            ci = boot_ci(ia, ic)
            if ci is None:
                continue
            lo, hi, n = ci
            shared = sorted(set(ia) & set(ic))
            mean = statistics.fmean(ic[k] for k in shared) - statistics.fmean(
                ia[k] for k in shared
            )
            b1, c1, p = (
                mcnemar(ia, ic)
                if all(v in (0.0, 1.0) for v in list(ia.values()) + list(ic.values()))
                else (None, None, None)
            )
            disc = f"{b1} / {c1}" if b1 is not None else "continuous"
            pv = f"{p:.3f}" if p is not None else "-"
            lines.append(
                f"| {task} | {ARM_NAME[a]} → {ARM_NAME[c]} | {mean:+.4f} | "
                f"[{lo:+.4f}, {hi:+.4f}] | {n} | {disc} | {pv} |"
            )
            detail.append(
                {
                    "task": task,
                    "a": a,
                    "c": c,
                    "mean": mean,
                    "lo": lo,
                    "hi": hi,
                    "n": n,
                    "disc_a_only": b1,
                    "disc_c_only": c1,
                    "p": p,
                }
            )

    # RULER per cell
    lines += [
        "",
        "## RULER per cell",
        "",
        "| cell | A | B | C | C-B mean diff (paired, per item) |",
        "|---|---|---|---|---|",
    ]
    for key in sorted(ruler):
        row = [key]
        for arm in ARMS:
            cell = ruler[key].get(arm)
            row.append(f"{cell['score']:.2f}" if cell else "-")
        cell_b, cell_c = ruler[key].get("b"), ruler[key].get("c")
        if cell_b and cell_c:
            fb = {i: statistics.fmean(f) for i, f in enumerate(cell_b["per_item"])}
            fc = {i: statistics.fmean(f) for i, f in enumerate(cell_c["per_item"])}
            ci = boot_ci(fb, fc)
            row.append(
                f"{(statistics.fmean(fc.values()) - statistics.fmean(fb.values())):+.3f} "
                f"[{ci[0]:+.3f}, {ci[1]:+.3f}]"
                if ci
                else "-"
            )
        else:
            row.append("-")
        lines.append("| " + " | ".join(row) + " |")

    # c32 regression
    lines += [
        "",
        "## c32 correctness regression",
        "",
        "| arm | items | batch invariance exact | invariance, >=16 chars | determinism exact | determinism, >=16 chars |",
        "|---|---|---|---|---|---|",
    ]
    for arm in ARMS:
        p = DATA / arm / "c32-regression.json"
        if p.exists():
            d = json.loads(p.read_text())
            lines.append(
                f"| {ARM_NAME[arm]} | {d['items']} | "
                f"{d['batch_invariance_exact']:.3f} | "
                f"{d.get('batch_invariance_prefix16', float('nan')):.3f} | "
                f"{d['determinism_exact']:.3f} | "
                f"{d.get('determinism_prefix16', float('nan')):.3f} |"
            )

    text = "\n".join(lines) + "\n"
    pathlib.Path(args.out).write_text(text)
    (DATA / "analysis.json").write_text(json.dumps(detail, indent=1))
    print(text)
    print(f"-> {args.out}")


if __name__ == "__main__":
    sys.exit(main())
