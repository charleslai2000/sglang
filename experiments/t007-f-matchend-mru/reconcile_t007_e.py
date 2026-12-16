#!/usr/bin/env python3
"""Reconcile frozen T007-E hit fields and send41 node-level reclaimability."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
spec = importlib.util.spec_from_file_location(
    "t007_f_driver", ROOT / "experiments/t007-f-matchend-mru/run_t007_f.py"
)
driver = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = driver
spec.loader.exec_module(driver)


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


def classify_snapshot(snap: dict, analysis: dict) -> dict:
    """Classify whole-node actions against this snapshot's as-of endpoint set."""
    windows = analysis["per_endpoint"]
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
        "tree_duplicate_references": analysis["duplicate_slot_references_in_tree"],
    }


def endpoints_asof(fixture: list[dict], through_send: int, current_send: int, stage: str) -> list[dict]:
    latest = {}
    for item in fixture[: through_send + 1]:
        latest[item["client"]] = item
    current = next(item for item in fixture if item["send_position"] == current_send)
    specs = []
    for client, item in sorted(latest.items()):
        if item["send_position"] == current_send and stage == "pre_pressure":
            specs.append({"client": client, "kind": "current-prompt", "tokens": item["prompt"]})
        else:
            specs.append({"client": client, "kind": "prompt", "tokens": item["prompt"]})
        finished = item["prompt"] + item["output"][:-1]
        kind = "inflight-finished-target" if item["send_position"] == current_send and stage != "finished" else "finished"
        specs.append({"client": client, "kind": kind, "tokens": finished})
    return specs


def inspect_condition(condition: str, original_path: str, cadence_path: str, fixture: list[dict]) -> dict:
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
        specs = endpoints_asof(fixture, 41, 41, stage)
        analysis = driver.analyze_windows(snap, specs, driver.d.WINDOW)
        snapshots[stage] = {
            **classify_snapshot(snap, analysis),
            "allocator_swa_available": snap["allocator"]["swa_available"],
            "swa_capacity_conservation": snap["capacity_conservation"]["swa"],
            "c00_endpoint_windows": analysis["per_endpoint"],
        }
        if not snapshots[stage]["swa_capacity_conservation"]["matches_capacity"]:
            raise AssertionError(f"SWA capacity does not reconcile at {stage}")
        if snapshots[stage]["tree_duplicate_references"]:
            raise AssertionError(f"duplicate SWA physical slots at {stage}")

    before = next(
        s
        for s in original["snapshots"]
        if s["send_position"] == 41 and s["stage"] == "before_evict_for_alloc"
    )
    nodes = before["nodes"]
    c00_r1 = snapshots["before_evict_for_alloc"]["c00_endpoint_windows"]
    prior_c00 = next(item for item in fixture if item["client"] == 0 and item["round"] == 0)
    r0_analysis = driver.analyze_windows(
        before,
        [
            {"client": 0, "kind": "r0-prompt", "tokens": prior_c00["prompt"]},
            {
                "client": 0,
                "kind": "r0-finished",
                "tokens": prior_c00["prompt"] + prior_c00["output"][:-1],
            },
        ],
        driver.d.WINDOW,
    )
    r0_prompt_slots = set(
        r0_analysis["per_endpoint"]["c00:r0-prompt"]["resident_physical_slot_ids"]
    )
    r0_finished_slots = set(
        r0_analysis["per_endpoint"]["c00:r0-finished"]["resident_physical_slot_ids"]
    )
    r0_slots = r0_prompt_slots | r0_finished_slots
    r1_slots = set(c00_r1["c00:prompt"]["resident_physical_slot_ids"]) | set(
        c00_r1["c00:finished"]["resident_physical_slot_ids"]
    )
    required_all = set().union(
        *(set(endpoint["resident_physical_slot_ids"]) for endpoint in c00_r1.values())
    )
    r0_old = r0_slots - r1_slots
    old_nodes = sorted({
        int(node_id)
        for endpoint in ("c00:r0-prompt", "c00:r0-finished")
        for node_id in r0_analysis["per_endpoint"][endpoint]["matched_path_node_ids"]
        if set(nodes[str(node_id)]["swa"] or []) & r0_old
    })

    return {
        "requests": hit_comparison,
        "send41": snapshots,
        "c00_r0": {
            "r0_prompt_window_slots": len(r0_prompt_slots),
            "r0_finished_window_slots": len(r0_finished_slots),
            "r0_prompt_finished_shared_slots": len(r0_prompt_slots & r0_finished_slots),
            "r0_window_union_slots": len(r0_slots),
            "r0_slots_outside_r1_windows": len(r0_old),
            "r0_old_slots_needed_by_any_asof_send41_endpoint": len(r0_old & required_all),
            "old_path_node_ids": old_nodes,
            "slots_needed_by_c00_r1_windows": len(r0_slots & r1_slots),
            "slots_needed_by_any_asof_send41_endpoint_window": len(
                r0_slots & required_all
            ),
            "node_states": {
                str(i): {
                    "parent": nodes[str(i)]["parent"],
                    "children": sorted(
                        int(child_id) for child_id, child in nodes.items()
                        if int(child["parent"]) == i
                    ),
                    "swa_lock": nodes[str(i)]["swa_lock"],
                    "swa_lru_rank_mru0": nodes[str(i)]["swa_lru_rank_mru0"],
                    "device_evictable_leaf": nodes[str(i)]["full_evictable_leaf"],
                    "swa_slots": len(nodes[str(i)]["swa"] or []),
                    "old_window_slots": len(set(nodes[str(i)]["swa"] or []) & r0_old),
                }
                for i in old_nodes
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    raw_fixture, _ = driver.d.build_fixture()
    result = {}
    for condition, paths in DEFAULTS.items():
        fixture = driver.d.prepare_history_fixture(
            raw_fixture,
            continuous_history=condition == "F",
            checkpoint_on_finish=True,
        )
        result[condition] = inspect_condition(condition, *paths, fixture)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
