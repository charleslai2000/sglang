#!/usr/bin/env python3
"""Analyze the frozen 4,200-case T021.2 confirmatory expansion."""

import hashlib
import json
import pathlib
import re
import sys

import numpy as np

OFFICIAL = re.compile(r"answer is \(?([ABCDEFGHIJ])\)?")

ROOT = pathlib.Path(sys.argv[1])
fixture_path = ROOT / "frozen-fixture.json"
a_path = ROOT / "a-generate/generate.json"
c_path = ROOT / "c-generate/generate.json"
fixture = json.loads(fixture_path.read_text())
A = json.loads(a_path.read_text())
C = json.loads(c_path.read_text())
assert (
    hashlib.sha256(fixture_path.read_bytes()).hexdigest()
    == (ROOT / "fixture.sha256").read_text().split()[0]
)
assert (
    hashlib.sha256((ROOT / "analysis-protocol.md").read_bytes()).hexdigest()
    == (ROOT / "protocol.sha256").read_text().split()[0]
)
assert len(A["rows"]) == len(C["rows"]) == 4200

def key(row):
    return tuple(row["key"])


am = {key(r): r for r in A["rows"]}
cm = {key(r): r for r in C["rows"]}
assert len(am) == len(cm) == 4200 and am.keys() == cm.keys()
subjects = sorted({k[0] for k in am})
assert len(subjects) == 14
paired = {}
per_subject = {}
for s in subjects:
    keys = sorted(k for k in am if k[0] == s)
    assert len(keys) == 300
    def official_correct(row):
        match = OFFICIAL.search(row["text"])
        extracted = match.group(1) if match else None
        return extracted == row["target"]
    aa = np.array([official_correct(am[k]) for k in keys], dtype=np.float64)
    cc = np.array([official_correct(cm[k]) for k in keys], dtype=np.float64)
    paired[s] = (aa, cc)
    per_subject[s] = {
        "n": 300,
        "A_correct": int(aa.sum()),
        "A_accuracy": float(aa.mean()),
        "C_correct": int(cc.sum()),
        "C_accuracy": float(cc.mean()),
        "C_minus_A_pp": float((cc.mean() - aa.mean()) * 100),
        "A_only_correct": int(((aa == 1) & (cc == 0)).sum()),
        "C_only_correct": int(((aa == 0) & (cc == 1)).sum()),
        "both_correct": int(((aa == 1) & (cc == 1)).sum()),
        "both_wrong": int(((aa == 0) & (cc == 0)).sum()),
    }
obs = np.mean([(paired[s][1] - paired[s][0]).mean() for s in subjects])
rng = np.random.default_rng(0)
reps = 30000
boot = np.zeros(reps, dtype=np.float64)
for s in subjects:
    aa, cc = paired[s]
    ix = rng.integers(0, len(aa), size=(reps, len(aa)))
    boot += (cc[ix] - aa[ix]).mean(axis=1) / len(subjects)
ci = np.percentile(boot * 100, [2.5, 97.5])
mean_a = np.mean([per_subject[s]["A_accuracy"] for s in subjects])
mean_c = np.mean([per_subject[s]["C_accuracy"] for s in subjects])
Aonly = sum(per_subject[s]["A_only_correct"] for s in subjects)
Conly = sum(per_subject[s]["C_only_correct"] for s in subjects)
summary = {
    "estimand": "equal-subject mean strict accuracy difference C-A across frozen independent expansion only",
    "n": 4200,
    "subjects": subjects,
    "n_per_subject": 300,
    "A_accuracy_equal_subject": mean_a,
    "C_accuracy_equal_subject": mean_c,
    "C_minus_A_pp": float(obs * 100),
    "paired_bootstrap_95ci_pp": [float(x) for x in ci],
    "bootstrap_replicates": reps,
    "bootstrap_seed": 0,
    "bootstrap_stratification": "resample 300 paired rows independently within each subject, then average 14 subject deltas equally",
    "A_only_correct": Aonly,
    "C_only_correct": Conly,
    "both_correct": sum(v["both_correct"] for v in per_subject.values()),
    "both_wrong": sum(v["both_wrong"] for v in per_subject.values()),
    "noninferiority_margin_pp": -2.0,
    "noninferiority_pass": bool(ci[0] > -2.0),
    "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
    "fixture_key_sha256": fixture["metadata"]["fixture_key_sha256"],
    "arms": {"A_manifest": A["manifest"], "C_manifest": C["manifest"]},
    "per_subject": per_subject,
}
out = ROOT / "paired-analysis.json"
out.write_text(json.dumps(summary, indent=2) + "\n")
print(
    json.dumps(
        {k: v for k, v in summary.items() if k not in ("per_subject", "arms")}, indent=2
    )
)
print(json.dumps(per_subject, indent=2))
