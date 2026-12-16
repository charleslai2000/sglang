#!/usr/bin/env python3
"""Reconcile frozen T007-E hit fields and send41 node-level reclaimability."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


DEFAULTS = {
    "E": (
        "/data/tmp/T007/T007-E-20261216/replay-E-corrected/E-send0-42.json",
        "/data/tmp/T007/T007-E-20261216/replay-E-production-cadence/E-send0-42.json",
    ),
    "F": (
        "/data/tmp/T007/T007-E-20261216/replay-F/F-send0-42.json",
        "/data/tmp/T007/T007-E-20261216/replay-F-production-cadence/F-send0-42.json",
    ),
}
HIT_FIELDS = (
    "send_position",
    "client",
    "round",
    "prompt_sha",
    "oracle_tokens",
    "full_hit_tokens",
    "joint_prefix_tokens",
)


def load_json(path: str) -> dict:
    return json.loads(Path(path).read_text())


def compare_requests(original: dict, cadence: dict) -> dict:
    old = {r["send_position"]: r for r in original["requests"]}
    new = {r["send_position"]: r for r in cadence["requests"]}
    if old.keys() != new.keys():
        raise AssertionError("original and cadence replay send positions differ")
    differences = []
    for send in sorted(old):
        row_diff = {
            field: [old[send].get(field), new[send].get(field)]
            for field in HIT_FIELDS
            if old[send].get(field) != new[send].get(field)
        }
        if row_diff:
            differences.append({"send_position": send, "differences": row_diff})
    return {
        "requests_compared": len(old),
        "fields": list(HIT_FIELDS),
        "different_requests": differences,
        "identical": not differences,
    }


def classify_snapshot(snap: dict) -> dict:
    """Classify whole-node actions against this snapshot's as-of endpoint set."""
    windows = snap["window_analysis"]["per_endpoint"]
    required = set().union(
        *(set(endpoint["resident_physical_slot_ids"]) for endpoint in windows.values())
    )
    all_resident = set()
    locked_outside = set()
    whole_internal = []
    whole_leaf = []
    partial = []
    for raw_id, node in snap["nodes"].items():
        slots = set(node["swa"] or [])
        if not slots:
            continue
        all_resident.update(slots)
        outside = slots - required
        if not outside:
            continue
        if node["swa_lock"]:
            locked_outside.update(outside)
            continue
        if outside == slots:
            row = {
                "node_id": int(raw_id),
                "slots": len(slots),
                "swa_lru_rank_mru0": node["swa_lru_rank_mru0"],
            }
            (whole_leaf if node["full_evictable_leaf"] else whole_internal).append(row)
        else:
            partial.append(
                {
                    "node_id": int(raw_id),
                    "outside_slots": len(outside),
                    "required_slots": len(slots & required),
                    "swa_lock": node["swa_lock"],
                }
            )

    return {
        "endpoint_count": len(windows),
        "required_resident_window_slots_unique": len(required),
        "tree_resident_swa_slots_unique": len(all_resident),
        "outside_slots": len(all_resident - required),
        "outside_locked_slots": len(locked_outside),
        "whole_internal_tombstone_slots": sum(x["slots"] for x in whole_internal),
        "whole_leaf_eviction_slots": sum(x["slots"] for x in whole_leaf),
        "must_split_slots": sum(x["outside_slots"] for x in partial),
        "whole_internal_node_count": len(whole_internal),
        "whole_leaf_nodes": whole_leaf,
        "partial_nodes": partial,
        "tree_duplicate_references": snap["window_analysis"][
            "duplicate_slot_references_in_tree"
        ],
    }


def inspect_condition(condition: str, original_path: str, cadence_path: str) -> dict:
    original = load_json(original_path)
    cadence = load_json(cadence_path)
    hit_comparison = compare_requests(original, cadence)
    if not hit_comparison["identical"]:
        raise AssertionError(f"cadence changed request hit fields: {hit_comparison}")
    snapshots = {}
    for stage in ("pre_pressure", "before_evict_for_alloc"):
        snap = next(
            s
            for s in original["snapshots"]
            if s["send_position"] == 41 and s["stage"] == stage
        )
        snapshots[stage] = {
            **classify_snapshot(snap),
            "allocator_swa_available": snap["allocator"]["swa_available"],
            "swa_capacity_conservation": snap["capacity_conservation"]["swa"],
        }
        if not snapshots[stage]["swa_capacity_conservation"]["matches_capacity"]:
            raise AssertionError(f"SWA capacity does not reconcile at {stage}")
        if snapshots[stage]["tree_duplicate_references"]:
            raise AssertionError(f"duplicate SWA physical slots at {stage}")

    expected_reclaimable = {
        "E": {"pre_pressure": (2081, 510), "before_evict_for_alloc": (1058, 510)},
        "F": {"pre_pressure": (2336, 255), "before_evict_for_alloc": (1313, 0)},
    }
    for stage, (internal, leaf) in expected_reclaimable[condition].items():
        actual = snapshots[stage]
        if (
            actual["whole_internal_tombstone_slots"] != internal
            or actual["whole_leaf_eviction_slots"] != leaf
            or actual["must_split_slots"] != 0
        ):
            raise AssertionError(f"unexpected {condition} {stage} node classification")

    before = next(
        s
        for s in original["snapshots"]
        if s["send_position"] == 41 and s["stage"] == "before_evict_for_alloc"
    )
    nodes = before["nodes"]
    r0_slots = set(nodes["2"]["swa"] or []) | set(nodes["4"]["swa"] or [])
    c00_r1 = before["window_analysis"]["per_endpoint"]
    r1_slots = set(c00_r1["c00:prompt"]["resident_physical_slot_ids"]) | set(
        c00_r1["c00:finished"]["resident_physical_slot_ids"]
    )
    required_all = set().union(
        *(set(endpoint["resident_physical_slot_ids"]) for endpoint in c00_r1.values())
    )
    if r0_slots & r1_slots or r0_slots & required_all:
        raise AssertionError("c00 R0 slots overlap an as-of-send41 valid endpoint window")
    if len(r0_slots) != 1278:
        raise AssertionError(f"unexpected c00 R0 window union: {len(r0_slots)}")

    return {
        "requests": hit_comparison,
        "send41": snapshots,
        "c00_r0": {
            "node_ids": [2, 4],
            "window_slots": len(r0_slots),
            "slots_needed_by_c00_r1_windows": len(r0_slots & r1_slots),
            "slots_needed_by_any_asof_send41_endpoint_window": len(
                r0_slots & required_all
            ),
            "node_states": {
                str(i): {
                    "parent": nodes[str(i)]["parent"],
                    "swa_lock": nodes[str(i)]["swa_lock"],
                    "swa_lru_rank_mru0": nodes[str(i)]["swa_lru_rank_mru0"],
                    "full_evictable_leaf": nodes[str(i)]["full_evictable_leaf"],
                    "swa_slots": len(nodes[str(i)]["swa"] or []),
                }
                for i in (2, 4)
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = {
        condition: inspect_condition(condition, *paths)
        for condition, paths in DEFAULTS.items()
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
