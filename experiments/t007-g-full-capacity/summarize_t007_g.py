#!/usr/bin/env python3
"""Compact capacity, hit-rate, and conservation summaries for T007-G."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path


def summarize(path: Path) -> dict:
    data = json.loads(path.read_text())
    rows = data["requests"]
    by_round: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        by_round[int(row["round"])].append(row)
    full = sum(int(row["full_hit_tokens"]) for row in rows)
    joint = sum(int(row["joint_prefix_tokens"]) for row in rows)
    oracle = sum(int(row["oracle_tokens"]) for row in rows)
    input_tokens = sum(int(row["prompt_len"]) for row in rows)
    full_short = next(
        (r for r in rows if int(r["full_hit_tokens"]) < int(r["oracle_tokens"])), None
    )
    first_loss = next(
        (r for r in rows if int(r["joint_prefix_tokens"]) < int(r["oracle_tokens"])), None
    )
    first_full_capacity = next(
        (e for e in data.get("capacity_events", []) if e["full_short_before"]), None
    )
    first_full_capacity_send = (
        None if first_full_capacity is None else int(first_full_capacity["send_position"])
    )

    def loss_reason(row: dict) -> str:
        if int(row["joint_prefix_tokens"]) >= int(row["oracle_tokens"]):
            return "oracle-preserved"
        # Capacity shortfall is temporal coincidence, not a victim/path link.
        # A cause may be set only by direct event-to-path evidence attached by
        # the focused replay; frozen aggregate rows intentionally remain UNKNOWN.
        direct = row.get("direct_causal_evidence")
        if direct and direct.get("victim_intersects_required_full_path"):
            return direct.get("cause", "direct-victim-path-loss")
        return "UNKNOWN"
    return {
        "path": str(path),
        "condition": data["condition"],
        "mode": data["mru_mode"],
        "requests": len(rows),
        "binary_sha256": data["runtime_config"]["rust_binary_sha256"],
        "totals": {
            "oracle": oracle,
            "full_hit": full,
            "joint_hit": joint,
            "input": input_tokens,
            "joint_over_oracle": joint / oracle if oracle else None,
            "joint_over_input": joint / input_tokens if input_tokens else None,
        },
        "mru_suppressed_matches": sum(
            bool(r.get("match_end_mru", {}).get("swa_match_end_mru_suppressed"))
            for r in rows
        ),
        "first_joint_loss": None
        if first_loss is None
        else {
            **{k: first_loss[k] for k in ("send_position", "client", "round", "oracle_tokens", "full_hit_tokens", "joint_prefix_tokens")},
            "reason": loss_reason(first_loss),
        },
        "first_oracle_full_miss": None
        if full_short is None
        else {k: full_short[k] for k in ("send_position", "client", "round", "oracle_tokens", "full_hit_tokens", "joint_prefix_tokens")},
        "first_independent_full_capacity_shortage": first_full_capacity,
        "full_shortfall_events": sum(bool(e["full_short_before"]) for e in data.get("capacity_events", [])),
        "swa_shortfall_events": sum(bool(e["swa_short_before"]) for e in data.get("capacity_events", [])),
        "reclaimed_full_during_full_shortage": sum(
            int(e.get("full_evicted_tokens", 0))
            for e in data.get("capacity_events", [])
            if e["full_short_before"]
        ),
        "reclaimed_full_during_swa_only_pressure": sum(
            int(e.get("full_evicted_tokens", 0))
            for e in data.get("capacity_events", [])
            if e["swa_short_before"] and not e["full_short_before"]
        ),
        "full_hit_summary_before_after_independent_shortage": {
            "before": {
                "requests": sum(
                    1 for r in rows if first_full_capacity_send is None or int(r["send_position"]) < first_full_capacity_send
                ),
                "joint": sum(
                    int(r["joint_prefix_tokens"]) for r in rows
                    if first_full_capacity_send is None or int(r["send_position"]) < first_full_capacity_send
                ),
                "oracle": sum(
                    int(r["oracle_tokens"]) for r in rows
                    if first_full_capacity_send is None or int(r["send_position"]) < first_full_capacity_send
                ),
            },
            "after": {
                "requests": sum(
                    1 for r in rows if first_full_capacity_send is not None and int(r["send_position"]) >= first_full_capacity_send
                ),
                "joint": sum(
                    int(r["joint_prefix_tokens"]) for r in rows
                    if first_full_capacity_send is not None and int(r["send_position"]) >= first_full_capacity_send
                ),
                "oracle": sum(
                    int(r["oracle_tokens"]) for r in rows
                    if first_full_capacity_send is not None and int(r["send_position"]) >= first_full_capacity_send
                ),
            },
        },
        "full_reclaimed_tokens": sum(int(r.get("full_evicted_since_prior", 0)) for r in rows),
        "swa_reclaimed_tokens": sum(int(r.get("swa_evicted_since_prior", 0)) for r in rows),
        "allocator_peak_used": data.get("allocator_peak_used"),
        "release_conservation": {
            "requests_checked": len(data.get("request_release_conservation", [])),
            "all_lock_released": all(x.get("lock_released") for x in data.get("request_release_conservation", [])),
            "all_request_kv_released": all(x.get("request_kv_released") for x in data.get("request_release_conservation", [])),
            "all_full_reconciled": all(x["full"]["accounted"] == x["full"]["capacity"] for x in data.get("request_release_conservation", [])),
            "all_swa_reconciled": all(x["swa"]["accounted"] == x["swa"]["capacity"] for x in data.get("request_release_conservation", [])),
        },
        "rounds": {
            str(round_id): {
                "requests": len(group),
                "oracle": sum(int(r["oracle_tokens"]) for r in group),
                "full_hit": sum(int(r["full_hit_tokens"]) for r in group),
                "joint_hit": sum(int(r["joint_prefix_tokens"]) for r in group),
                "full_miss_requests": sum(
                    int(r["full_hit_tokens"]) < int(r["oracle_tokens"]) for r in group
                ),
                "joint_miss_requests": sum(
                    int(r["joint_prefix_tokens"]) < int(r["oracle_tokens"]) for r in group
                ),
                "first_joint_loss_send": next(
                    (int(r["send_position"]) for r in group
                     if int(r["joint_prefix_tokens"]) < int(r["oracle_tokens"])), None
                ),
                "input": sum(int(r["prompt_len"]) for r in group),
                "peak_full_used": max(
                    (x["peak_used"]["full"] for x in data.get("request_release_conservation", [])
                     if int(x["round"]) == round_id), default=None
                ),
                "peak_swa_used": max(
                    (x["peak_used"]["swa"] for x in data.get("request_release_conservation", [])
                     if int(x["round"]) == round_id), default=None
                ),
                "max_full_extra_during_request": max(
                    (x["peak_extra_used"]["full"] for x in data.get("request_release_conservation", [])
                     if int(x["round"]) == round_id), default=None
                ),
                "max_swa_extra_during_request": max(
                    (x["peak_extra_used"]["swa"] for x in data.get("request_release_conservation", [])
                     if int(x["round"]) == round_id), default=None
                ),
                "joint_over_oracle": (
                    sum(int(r["joint_prefix_tokens"]) for r in group)
                    / sum(int(r["oracle_tokens"]) for r in group)
                    if sum(int(r["oracle_tokens"]) for r in group)
                    else None
                ),
            }
            for round_id, group in sorted(by_round.items())
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = [summarize(path) for path in args.inputs]
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
