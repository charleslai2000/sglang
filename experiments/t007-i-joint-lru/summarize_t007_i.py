#!/usr/bin/env python3
"""Strict offline T007-I acceptance and T007-H comparison."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

EXPECTED = {"E": 9_533_447, "F": 9_727_247}
H_TOTALS = {
    "E": {"full": 8_376_117, "joint": 4_615_687, "oracle": 9_533_447},
    "F": {"full": 7_172_844, "joint": 617_352, "oracle": 9_727_247},
}
FROZEN_D = Path("/data/tmp/T007/T007-D-20261216/cells")
ROOT = Path("/data/tmp/T007/T007-I-20261216")


def read_json(path: Path):
    return json.loads(path.read_text())


def sha256(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exact_identities(rows):
    return [
        (row["send_position"], row["client"], row["round"], row["prompt_sha"])
        for row in rows
    ]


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
        frozen_path = FROZEN_D / (
            "fixed-52480/fixed-52480.json"
            if condition == "E"
            else "continuous-52480/continuous-52480.json"
        )
        frozen = read_json(frozen_path)["requests"]
        identities_ok = len(rows) == len(frozen) == 800 and exact_identities(rows) == exact_identities(frozen)
        oracle = sum(row["oracle_tokens"] for row in rows)
        full = sum(row["full_hit_tokens"] for row in rows)
        joint = sum(row["joint_prefix_tokens"] for row in rows)
        total_input = sum(row["prompt_len"] for row in rows)
        runtime = result["runtime"]
        mappings = [
            row["mapping_reconciliation"]
            for row in rows
            if "mapping_reconciliation" in row
        ]
        actual_mapping_audits = [
            row["actual_swa_mapping_audit"]
            for row in rows
            if "actual_swa_mapping_audit" in row
        ]
        map_tables_ok = bool(mappings) and all(
            all(
                part[key]
                for part in scene.values()
                for key in (
                    "virtual_to_physical_inverse_ok",
                    "physical_to_virtual_inverse_ok",
                    "mapping_count_matches_allocator",
                    "ledger_equals_tree_value_refs",
                    "ledger_equals_allocator_allocated_count",
                )
            )
            for scene in mappings
        )
        actual_reads = result["actual_swa_read_mapping_checks"]
        actual_reads_ok = len(actual_reads) == 800 and all(
            event["full_owner_rows_all_mapped"]
            and event["full_p2v_inverse_matches_owner"]
            and event["storage_rows_all_mapped"]
            and event["runtime_read_rows_all_mapped"]
            and event["runtime_read_rows_equal_storage_mapping"]
            and event["current_swa_p2v_inverse_matches_owner"]
            for event in actual_reads
        )
        metadata_audit_reported = (
            len(actual_mapping_audits) == len(mappings)
            and bool(actual_mapping_audits)
            and all(
            "all_live_tree_ref_owner_mapping_failures" in scene
            and "unpairable_swa_references" in scene
            for scene in actual_mapping_audits
            )
        )
        budget_ok = (
            runtime["budget_reconciles_exactly"]
            and runtime["budget_bytes"] == 15_917_293_568
            and runtime["arena_bytes"] == 15_911_919_616
            and runtime["fixed_bytes"] == 5_373_952
            and max(row["request_peak_kv_bytes"] for row in rows) <= runtime["arena_bytes"]
        )
        route_ok = (
            runtime["eviction_policy"] == "joint_lru"
            and runtime["evicts_by_joint_lru"] is True
            and runtime["supports_joint_eviction"] is True
            and runtime["mru_suppression"] is None
            and any(row["match_observation"]["mru_refresh_suppressed"] is False for row in rows)
            and len(result["joint_lru_walks"]) > 0
            and len(result["joint_lru_victims"]) > 0
        )
        release_ok = (
            len(rows) == 800
            and all(row["lock_returned_after_release"] for row in rows)
            and all(row["decode_owned_tokens_after_release"] == 0 for row in rows)
            and not result["allocator_accounting_errors_final"]
            and all(not event["accounting_errors"] for event in result["native_reclaims"])
        )
        rounds = result["rounds"]
        acceptance = {
            "requests_800": len(rows) == 800,
            "frozen_identities_exact": identities_ok,
            "oracle_total_exact": oracle == EXPECTED[condition],
            "full_hit_equals_oracle_every_request": all(row["full_hit_tokens"] == row["oracle_tokens"] for row in rows),
            "joint_hit_equals_oracle_every_request": all(row["joint_prefix_tokens"] == row["oracle_tokens"] for row in rows),
            "native_joint_lru_walk_and_victim_observed": route_ok,
            "original_byte_budget_and_peak_respected": budget_ok,
            "request_release_and_allocator_conserved": release_ok,
            "tree_mapping_tables_and_ledger_reconcile": map_tables_ok,
            "actual_matched_prefix_swa_read_mapping_valid": actual_reads_ok,
            "global_tree_ref_mapping_state_reported": metadata_audit_reported,
        }
        cells[condition] = {
            "result_path": str(path),
            "result_sha256": sha256(path),
            "acceptance": acceptance,
            "totals": {
                "requests": len(rows),
                "oracle_tokens": oracle,
                "full_hit_tokens": full,
                "joint_hit_tokens": joint,
                "joint_over_oracle": joint / oracle if oracle else 1.0,
                "joint_over_input": joint / total_input if total_input else 1.0,
                "full_exact_requests": sum(row["full_hit_tokens"] == row["oracle_tokens"] for row in rows),
                "joint_exact_requests": sum(row["joint_prefix_tokens"] == row["oracle_tokens"] for row in rows),
            },
            "t007_h_comparison": {
                "h_joint_tokens": H_TOTALS[condition]["joint"],
                "joint_token_delta": joint - H_TOTALS[condition]["joint"],
                "h_joint_over_oracle": H_TOTALS[condition]["joint"] / H_TOTALS[condition]["oracle"],
                "joint_over_oracle_delta": (joint - H_TOTALS[condition]["joint"]) / oracle,
            },
            "first_capacity_pressure": next((event for event in result["native_reclaims"] if not event["fits_before"]), None),
            "first_joint_miss": next((row for row in rows if row["joint_prefix_tokens"] < row["oracle_tokens"]), None),
            "first_full_miss": next((row for row in rows if row["full_hit_tokens"] < row["oracle_tokens"]), None),
            "rounds": rounds,
            "reclaim": {
                "reclaim_observations": len(result["native_reclaims"]),
                "pressure_observations": sum(not event["fits_before"] for event in result["native_reclaims"]),
                "joint_walks": len(result["joint_lru_walks"]),
                "actual_joint_victims": len(result["joint_lru_victims"]),
                "full_reclaimed_units": sum(event["full_reclaimed_units"] for event in result["native_reclaims"]),
                "swa_reclaimed_units": sum(event["swa_reclaimed_units"] for event in result["native_reclaims"]),
                "component_fallbacks": result["joint_lru_fallback_count"],
                "component_fallback_reasons": result["joint_lru_fallback_reasons"],
                "pack_counters": result["native_allocator_stats_end"],
            },
            "mapping": {
                "scene_count": len(mappings),
                "actual_metadata_scenes": actual_mapping_audits,
                "joint_hit_owner_read_checks": len(actual_reads),
                "all_owner_read_checks_valid": actual_reads_ok,
                "global_tree_ref_mapping_scenes": [
                    {
                        "tree_swa_references": scene["tree_swa_references"],
                        "unpairable_swa_references": scene["unpairable_swa_references"],
                        "all_live_tree_ref_owner_mapping_failures": scene[
                            "all_live_tree_ref_owner_mapping_failures"
                        ],
                        "all_pairable_live_tree_refs_have_current_owner_mapping": scene[
                            "all_pairable_live_tree_refs_have_current_owner_mapping"
                        ],
                    }
                    for scene in actual_mapping_audits
                ],
            },
            "direct_causal_context": None if not result["summary"]["first_joint_miss"] else result["summary"]["first_joint_miss"].get("direct_causal_context"),
        }

    summary = {
        "goal": "T007-I native Unified Memory joint_lru CPU verification",
        "baseline": "db930079c46c154c83c5a13b2e777c41e34f2486",
        "upstream": "168f85b3a1d85935da845cef2dd7fdd777329db1",
        "budget_bytes": 15_917_293_568,
        "overall_acceptance": "PASS" if all(all(c["acceptance"].values()) for c in cells.values()) else "FAIL",
        "cells": cells,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({
        "summary_path": str(args.out),
        "overall_acceptance": summary["overall_acceptance"],
        "cells": {name: {"acceptance": cell["acceptance"], "totals": cell["totals"]} for name, cell in cells.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
