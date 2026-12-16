#!/usr/bin/env python3
"""Strict offline acceptance and comparison summarizer for T007-H CPU cells."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

EXPECTED = {"E": 9_533_447, "F": 9_727_247}
ROOT = Path("/data/tmp/T007/T007-H-20261216")
FROZEN_D = Path("/data/tmp/T007/T007-D-20261216/cells")
FROZEN_LOW = Path("/data/tmp/T007/T007-F-20261216/full")
FROZEN_HIGH = Path("/data/tmp/T007/T007-G-20261216")


def read_json(path: Path):
    return json.loads(path.read_text())


def pct(num: int, den: int) -> float:
    return num / den if den else 1.0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--e", type=Path, required=True)
    parser.add_argument("--f", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "summary.json")
    args = parser.parse_args()

    cells = {}
    for condition, path in (("E", args.e), ("F", args.f)):
        result = read_json(path)
        rows = result["requests"]
        expected_path = FROZEN_D / (
            "fixed-52480/fixed-52480.json"
            if condition == "E"
            else "continuous-52480/continuous-52480.json"
        )
        frozen_rows = read_json(expected_path)["requests"]
        identities = lambda rs: [
            (x["send_position"], x["client"], x["round"], x["prompt_sha"])
            for x in rs
        ]
        identity_ok = len(rows) == len(frozen_rows) == 800 and identities(rows) == identities(frozen_rows)
        oracle = sum(row["oracle_tokens"] for row in rows)
        full = sum(row["full_hit_tokens"] for row in rows)
        joint = sum(row["joint_prefix_tokens"] for row in rows)
        input_tokens = sum(row["prompt_len"] for row in rows)
        first_pressure = next(
            (event for event in result["native_reclaims"] if not event["fits_before"]),
            None,
        )
        first_joint_miss = next(
            (row for row in rows if row["joint_prefix_tokens"] < row["oracle_tokens"]),
            None,
        )
        first_full_miss = next(
            (row for row in rows if row["full_hit_tokens"] < row["oracle_tokens"]),
            None,
        )
        miss_event = next(
            (
                event
                for event in result["native_reclaims"]
                if first_joint_miss is not None
                and event["send_position"] == first_joint_miss["send_position"]
            ),
            None,
        )
        direct_victim_id = (
            None
            if first_joint_miss is None or first_joint_miss.get("miss_cause") is None
            else first_joint_miss["miss_cause"].get("victim_node_id")
        )
        causal_victims = [
            event
            for event in result["native_leaf_victims"]
            if direct_victim_id is not None and event.get("node_id") == direct_victim_id
        ]
        initial = result["native_allocator_stats_start"]
        final = result["native_allocator_stats_end"]
        mapping_scenes = [
            row["mapping_reconciliation"]
            for row in rows
            if "mapping_reconciliation" in row
        ]
        mapping_integrity = bool(mapping_scenes) and all(
            all(
                component[name]
                for component in scene.values()
                for name in (
                    "virtual_to_physical_inverse_ok",
                    "physical_to_virtual_inverse_ok",
                    "mapping_count_matches_allocator",
                    "ledger_equals_tree_value_refs",
                    "ledger_equals_allocator_allocated_count",
                )
            )
            for scene in mapping_scenes
        )
        compaction = {}
        for name in initial:
            compaction[name] = {}
            for key in ("flush_calls", "flush_moves", "pages_absorbed", "device_packs"):
                before = initial[name].get(key)
                after = final[name].get(key)
                compaction[name][key + "_delta"] = (
                    None if before is None or after is None else after - before
                )
        low_summary = read_json(FROZEN_LOW / f"{condition}-paired-summary.json")
        low_on = next(row for row in low_summary if row["mode"] == "on")
        high_summary = read_json(FROZEN_HIGH / f"high-full-{condition}" / "summary.json")[0]
        acceptance = {
            "request_count_800": len(rows) == 800,
            "identities_and_hashes_exact": identity_ok,
            "oracle_total_exact": oracle == EXPECTED[condition],
            "full_hit_every_request_equals_oracle": all(
                row["full_hit_tokens"] == row["oracle_tokens"] for row in rows
            ),
            "joint_hit_every_request_equals_oracle": all(
                row["joint_prefix_tokens"] == row["oracle_tokens"] for row in rows
            ),
            "budget_exact_and_not_exceeded": (
                result["runtime"]["budget_reconciles_exactly"]
                and result["runtime"]["budget_bytes"] <= 15_917_293_568
            ),
            "rust_native_unified_path": (
                result["runtime"]["allocator_class"] == "ChainAllocator"
                and result["runtime"]["arena_class"] == "KVArena"
                and result["runtime"]["tree_core_class"] == "RustUnifiedTreeCoreInspector"
            ),
            "request_release_and_allocator_accounting": (
                len(rows) == 800
                and all(row["lock_returned_after_release"] for row in rows)
                and all(row["decode_owned_tokens_after_release"] == 0 for row in rows)
                and not result["allocator_accounting_errors_final"]
            ),
            "simultaneous_joint_peak_within_arena": all(
                row["request_peak_kv_bytes"] <= result["runtime"]["arena_bytes"]
                for row in rows
            ),
            "native_mapping_and_ledger_integrity_at_captured_scenes": mapping_integrity,
        }
        cells[condition] = {
            "result_path": str(path),
            "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "acceptance": acceptance,
            "totals": {
                "requests": len(rows),
                "oracle_tokens": oracle,
                "full_hit_tokens": full,
                "joint_hit_tokens": joint,
                "joint_over_oracle": pct(joint, oracle),
                "joint_over_input": pct(joint, input_tokens),
                "full_exact_requests": sum(row["full_hit_tokens"] == row["oracle_tokens"] for row in rows),
                "joint_exact_requests": sum(row["joint_prefix_tokens"] == row["oracle_tokens"] for row in rows),
            },
            "first_native_capacity_pressure": first_pressure,
            "first_full_miss": first_full_miss,
            "first_joint_miss": first_joint_miss,
            "first_joint_miss_cause": None if first_joint_miss is None else first_joint_miss.get("miss_cause"),
            "reclaim_during_first_joint_miss": miss_event,
            "victim_events_for_direct_path_cause": causal_victims,
            "rounds": result["rounds"],
            "peak_native_resident": result["peak_native_resident"],
            "allocator_compaction_counters": compaction,
            "native_reclaim_calls": len(result["native_reclaims"]),
            "native_reclaim_pressure_calls": sum(
                not event["fits_before"] for event in result["native_reclaims"]
            ),
            "native_reclaimed_units": {
                "full": sum(
                    event["full_reclaimed_units"]
                    for event in result["native_reclaims"]
                ),
                "swa": sum(
                    event["swa_reclaimed_units"]
                    for event in result["native_reclaims"]
                ),
            },
            "independent_available_estimate_shortfalls": {
                "full": sum(
                    event["demand"]["full_tokens"]
                    > event["full_available_estimate_before"]
                    for event in result["native_reclaims"]
                ),
                "swa": sum(
                    any(
                        amount > event["swa_available_estimate_before"]
                        for amount in event["demand"]["window_tokens"].values()
                    )
                    for event in result["native_reclaims"]
                ),
            },
            "native_leaf_or_internal_victim_events": len(result["native_leaf_victims"]),
            "mapping_scene_count": len(mapping_scenes),
            "t007_f_g_low_full_frozen": {
                "mode": low_on["mode"],
                "totals": low_on["totals"],
                "first_joint_loss": low_on["first_joint_loss"],
            },
            "t007_g_high_full_frozen": {
                "totals": high_summary["totals"],
                "first_joint_loss": high_summary["first_joint_loss"],
                "full_shortfall_events": high_summary["full_shortfall_events"],
                "swa_shortfall_events": high_summary["swa_shortfall_events"],
            },
        }
    overall = all(
        all(cell["acceptance"].values()) for cell in cells.values()
    )
    summary = {
        "goal": "T007-H native Unified Memory at the original KV byte budget",
        "baseline": "f0a98623e73149aea79d0cb5d03e5472ac0bff0f",
        "upstream": "168f85b3a1d85935da845cef2dd7fdd777329db1",
        "original_budget_bytes": 15_917_293_568,
        "overall_acceptance": "PASS" if overall else "FAIL",
        "cells": cells,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({
        "summary_path": str(args.out),
        "overall_acceptance": summary["overall_acceptance"],
        "cells": {k: v["totals"] for k, v in cells.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
