#!/usr/bin/env python3
"""Freeze sampled cases using exact official A lm-eval message histories."""

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t0212")
EXP = pathlib.Path(sys.argv[1])
FIX = EXP / "frozen-fixture.json"
D = json.loads(FIX.read_text())


def load_official():
    rows = {}
    for p in (ROOT / "protocol-corrected-official-pair-a/lm_eval/gemma4").glob(
        "samples_mmlu_pro_*.jsonl"
    ):
        for line in p.open():
            r = json.loads(line)
            rows.setdefault(r["doc"]["category"], []).append(r)
    return rows


histories = load_official()
count = 0
for case in D["cases"]:
    subject = case["doc"]["category"]
    if not histories.get(subject):
        raise SystemExit(f"missing official history {subject}")
    official = json.loads(histories[subject][0]["arguments"]["gen_args_0"]["arg_0"][0])
    if len(official) != 12 or [m["role"] for m in official] != ["system"] + ["user", "assistant"] * 5 + ["user"]:
        raise SystemExit(f"unexpected official fewshot structure for {subject}")
    case["messages"] = official[:-1] + case["messages"][-1:]
    case["messages"][-1]["content"] = case["messages"][-1]["content"].replace(
        "\\n", "\n"
    )
    count += 1
D["metadata"]["fewshot_prefix_source"] = (
    "exact contemporaneous official A lm_eval 0.4.13 serialized chat histories from protocol-corrected shared-840; for each subject take the first official case history, preserve system plus all five user/assistant exemplar turns byte-for-byte, replace only the final query with the frozen sampled test document"
)
D["metadata"]["fewshot_prefix_sha256_by_subject"] = {}
for s in sorted(histories):
    msg = json.loads(histories[s][0]["arguments"]["gen_args_0"]["arg_0"][0])[:-1]
    D["metadata"]["fewshot_prefix_sha256_by_subject"][s] = hashlib.sha256(
        json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
D["metadata"]["prompt_finalization"] = (
    "sample IDs/order unchanged; exact system and five demonstration turns copied from official A sample; final test question built from frozen test doc; no scores consulted"
)
FIX.write_text(json.dumps(D, ensure_ascii=False, indent=2) + "\n")
proto = EXP / "analysis-protocol.md"
s = proto.read_text()
s = s.replace(
    "Generation: same frozen A/C run configuration",
    "Few-shot messages: exact serialized system and five user/assistant exemplar turns from contemporaneous official A lm_eval sample histories are frozen in the fixture metadata; preserve them byte-for-byte and replace only the final query with each sampled test question formatted by the official MMLU-Pro task.\n\nGeneration: same frozen A/C run configuration",
)
proto.write_text(s)
for name in ("frozen-fixture.json", "analysis-protocol.md"):
    h = hashlib.sha256((EXP / name).read_bytes()).hexdigest()
    (
        EXP / ("fixture.sha256" if name == "frozen-fixture.json" else "protocol.sha256")
    ).write_text(h + "  " + name + "\n")
print(
    json.dumps(
        {
            "cases_finalized": count,
            "fixture_sha256": hashlib.sha256(FIX.read_bytes()).hexdigest(),
            "protocol_sha256": hashlib.sha256(proto.read_bytes()).hexdigest(),
            "sample_ids_preserved": True,
        },
        indent=2,
    )
)
