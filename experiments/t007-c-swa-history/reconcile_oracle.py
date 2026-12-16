#!/usr/bin/env python3
"""Recompute Oracle labels on completed T007-C cache traces."""

import argparse
import json
import shutil
from pathlib import Path

from run_t007_c import (
    build_fixture,
    prepare_history_fixture,
    summarize_reused_r1_d,
)


def reconcile(path: Path, *, continuous: bool, backup_dir: Path) -> dict:
    raw = json.loads(path.read_text())
    fixture, _ = build_fixture()
    expected = prepare_history_fixture(
        fixture, continuous_history=continuous, checkpoint_on_finish=False
    )
    if len(raw["requests"]) != len(expected) or raw["request_count"] != len(expected):
        raise AssertionError(f"request count mismatch in {path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / path.name
    if not backup_path.exists():
        shutil.copy2(path, backup_path)

    rows = {item["send_position"]: item for item in expected}
    for row in raw["requests"]:
        item = rows[row["send_position"]]
        if row["prompt_sha"] != item["prompt_sha"]:
            raise AssertionError(f"prompt hash mismatch at send {row['send_position']}")
        for key in (
            "oracle_same_client_tokens",
            "oracle_cross_client_tokens",
            "oracle_tokens",
        ):
            row[key] = item[key]
        row["oracle_fraction"] = (
            row["joint_prefix_tokens"] / row["oracle_tokens"]
            if row["oracle_tokens"]
            else 1.0
        )
        row["same_client_oracle_fraction"] = (
            min(row["joint_prefix_tokens"], row["oracle_same_client_tokens"])
            / row["oracle_same_client_tokens"]
            if row["oracle_same_client_tokens"]
            else 1.0
        )

    raw["oracle_same_client_tokens"] = sum(
        row["oracle_same_client_tokens"] for row in raw["requests"]
    )
    raw["oracle_cross_client_tokens_non_additive"] = sum(
        row["oracle_cross_client_tokens"] for row in raw["requests"]
    )
    raw["oracle_tokens"] = sum(row["oracle_tokens"] for row in raw["requests"])
    raw["oracle_fraction"] = raw["joint_reusable_tokens"] / max(
        1, raw["oracle_tokens"]
    )

    for round_row in raw["per_round"]:
        subset = [row for row in raw["requests"] if row["round"] == round_row["round"]]
        round_row["oracle_same_client_tokens"] = sum(
            row["oracle_same_client_tokens"] for row in subset
        )
        round_row["oracle_cross_client_tokens_non_additive"] = sum(
            row["oracle_cross_client_tokens"] for row in subset
        )
        round_row["oracle_unique_union_tokens"] = sum(
            row["oracle_tokens"] for row in subset
        )
        round_row["joint_vs_unique_oracle_rate"] = round_row[
            "joint_reusable_tokens"
        ] / max(1, round_row["oracle_unique_union_tokens"])

    old_failure = raw.get("first_failure")
    first_bad = next(
        (
            row
            for row in raw["requests"]
            if row["oracle_tokens"] > row["joint_prefix_tokens"]
        ),
        None,
    )
    if first_bad is None:
        raw["first_failure"] = None
    else:
        if old_failure is None or old_failure["send_position"] != first_bad["send_position"]:
            raise AssertionError(
                "corrected Oracle changes first mismatch; a fresh cache trace is required"
            )
        for key in (
            "oracle_same_client_tokens",
            "oracle_cross_client_tokens",
            "oracle_tokens",
        ):
            old_failure[key] = first_bad[key]
        old_failure["oracle_fraction"] = first_bad["oracle_fraction"]
        old_failure["same_client_oracle_fraction"] = first_bad[
            "same_client_oracle_fraction"
        ]
        raw["first_failure"] = old_failure

    path.write_text(json.dumps(raw, indent=2) + "\n")
    return {
        "path": str(path),
        "requests": len(raw["requests"]),
        "oracle_same_client_tokens": raw["oracle_same_client_tokens"],
        "oracle_cross_client_tokens_non_additive": raw[
            "oracle_cross_client_tokens_non_additive"
        ],
        "oracle_tokens": raw["oracle_tokens"],
        "first_failure_send": first_bad["send_position"] if first_bad else None,
        "superseded_copy": str(backup_dir / path.name),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    backup_dir = args.out / "superseded-pre-oracle-reconciliation"
    results = [
        reconcile(
            args.out / "C-fixed-prompt-only.json",
            continuous=False,
            backup_dir=backup_dir,
        ),
        reconcile(
            args.out / "D-continuous-prompt-only.json",
            continuous=True,
            backup_dir=backup_dir,
        ),
    ]
    fixture, _ = build_fixture()
    r1_path = Path(
        "/data/tmp/T007/T007-B-R1-20261216T0604Z/"
        "D-full-1123829-swa-40960.json"
    )
    a_path = args.out / "A-reused-R1-D.json"
    backup_dir.mkdir(parents=True, exist_ok=True)
    a_backup = backup_dir / a_path.name
    if not a_backup.exists():
        shutil.copy2(a_path, a_backup)
    existing_a = json.loads(a_path.read_text())
    fixed_oracle = prepare_history_fixture(
        fixture, continuous_history=False, checkpoint_on_finish=True
    )
    a_by_send = {row["send_position"]: row for row in existing_a["requests"]}
    a_matches = len(a_by_send) == len(fixed_oracle) and all(
        a_by_send[row["send_position"]]["prompt_sha"] == row["prompt_sha"]
        and a_by_send[row["send_position"]]["oracle_tokens"] == row["oracle_tokens"]
        for row in fixed_oracle
    )
    if a_matches:
        reused_a = existing_a
    else:
        reused_a = summarize_reused_r1_d(fixture, r1_path)
        a_path.write_text(json.dumps(reused_a, indent=2) + "\n")
    results.insert(
        0,
        {
            "path": str(a_path),
            "requests": reused_a["request_count"],
            "oracle_same_client_tokens": reused_a["oracle_same_client_tokens"],
            "oracle_cross_client_tokens_non_additive": reused_a[
                "oracle_cross_client_tokens_non_additive"
            ],
            "oracle_tokens": reused_a["oracle_tokens"],
            "r1_source_sha256": reused_a["source_sha256"],
            "reused_without_rerun": True,
            "superseded_copy": str(backup_dir / a_path.name),
        },
    )
    summary_path = args.out / "summary.json"
    summary = json.loads(summary_path.read_text())
    for row in summary:
        name = row["condition"]
        target = "C-fixed-prompt-only.json" if name == "C-fixed-prompt-only" else None
        if name == "D-continuous-prompt-only":
            target = "D-continuous-prompt-only.json"
        if name == "A-fixed-history-native-finished-reused-R1-D":
            target = "A-reused-R1-D.json"
        if target:
            data = json.loads((args.out / target).read_text())
            for key in (
                "oracle_same_client_tokens",
                "oracle_cross_client_tokens_non_additive",
                "oracle_tokens",
                "first_failure",
                "per_round",
                "requests",
                "oracle_fraction",
            ):
                if key in data:
                    row[key] = data[key]
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    (args.out / "oracle-reconciliation.json").write_text(
        json.dumps(results, indent=2) + "\n"
    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
