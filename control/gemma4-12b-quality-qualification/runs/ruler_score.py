#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T021 — score RULER predictions with RULER's own metric functions.

Uses `string_match_all` / `string_match_part` from RULER's
`scripts/eval/synthetic/constants.py`, so the score definition is the official
one; only NeMo's manifest reader (used by RULER's `evaluate.py`) is bypassed
because NeMo is not installed and adds nothing to the metric.

    ruler_score.py --arms a b c
    -> /data/.../t021/ruler-scores.json with per-cell scores and per-item flags
"""

import argparse
import json
import pathlib
import sys

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t021")
RULER_EVAL = "/home/ubuntu/workspaces/3rdparty/RULER-t021/scripts/eval/synthetic"
sys.path.insert(0, RULER_EVAL)
from constants import TASKS as RULER_METRICS  # noqa: E402

TASK_FAMILY = {
    "niah_single_1": "niah",
    "niah_single_2": "niah",
    "niah_single_3": "niah",
    "niah_multikey_1": "niah",
    "niah_multikey_2": "niah",
    "niah_multivalue": "niah",
    "niah_multiquery": "niah",
    "vt": "variable_tracking",
    "cwe": "common_words_extraction",
    "fwe": "freq_words_extraction",
    "qa_1": "qa",
    "qa_2": "qa",
}
LENGTHS = [8192, 16384, 30720]


def item_flags(pred, outputs):
    """Per-reference hit flags for one prediction (same rule as the metric fn)."""
    return [1.0 if r.lower() in pred.lower() else 0.0 for r in outputs]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", nargs="+", required=True)
    ap.add_argument("--tasks", nargs="+", default=None)
    args = ap.parse_args()

    tasks = args.tasks
    if tasks is None:
        have = sorted(
            {
                p.name.split(".")[0]
                for p in (DATA / args.arms[0] / "ruler").glob("*.jsonl")
            }
        )
        tasks = have

    out = {}
    for task in tasks:
        metric = RULER_METRICS[TASK_FAMILY[task]]["metric_fn"]
        for length in LENGTHS:
            cell = {}
            for arm in args.arms:
                p = DATA / arm / "ruler" / f"{task}.{length}.jsonl"
                if not p.exists():
                    continue
                rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
                preds = [r["pred"] for r in rows]
                refs = [r["outputs"] for r in rows]
                score = metric(preds, refs)
                per_item = [item_flags(pr, rf) for pr, rf in zip(preds, refs)]
                cell[arm] = {
                    "n": len(rows),
                    "score": score,
                    "per_item": per_item,
                    "errors": sum(1 for r in rows if r["pred"].startswith("__ERROR__")),
                }
            if cell:
                key = f"{task}@{length}"
                out[key] = cell
                line = " ".join(
                    f"{a}={c['score']:.2f}(n={c['n']})" for a, c in sorted(cell.items())
                )
                print(f"{key:28s} {line}")

    (DATA / "ruler-scores.json").write_text(json.dumps(out, indent=1))
    print(f"json: {DATA / 'ruler-scores.json'}")


if __name__ == "__main__":
    main()
