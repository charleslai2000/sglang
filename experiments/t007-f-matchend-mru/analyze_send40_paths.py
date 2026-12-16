#!/usr/bin/env python3
"""Offline slot/node attribution for c00 R0 and R1 around send40."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
spec = importlib.util.spec_from_file_location(
    "t007_f_driver", ROOT / "experiments/t007-f-matchend-mru/run_t007_f.py"
)
d = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = d
spec.loader.exec_module(d)


def intervals(values: list[int]) -> list[list[int]]:
    points = sorted(set(int(x) for x in values))
    if not points:
        return []
    out = []
    start = prev = points[0]
    for point in points[1:]:
        if point != prev + 1:
            out.append([start, prev + 1])
            start = point
        prev = point
    out.append([start, prev + 1])
    return out


def describe_endpoint(snap: dict, analysis: dict, owner: str) -> dict:
    stats = analysis["per_endpoint"][owner]
    nodes = snap["nodes"]
    children: dict[int, list[int]] = {}
    for child, row in nodes.items():
        children.setdefault(int(row["parent"]), []).append(int(child))
    path = []
    for node_id in stats["matched_path_node_ids"]:
        row = nodes[str(int(node_id))]
        path.append({
            "node_id": int(node_id),
            "parent": row["parent"],
            "children": sorted(children.get(int(node_id), [])),
            "edge_tokens": len(row["edge"]),
            "full_slot_intervals": intervals(row["full"]),
            "swa_slot_intervals": intervals(row["swa"]),
            "full_lock": row["full_lock"],
            "swa_lock": row["swa_lock"],
            "full_lru_rank_mru0": row["full_lru_rank_mru0"],
            "swa_lru_rank_mru0": row["swa_lru_rank_mru0"],
            "full_evictable_leaf": row["full_evictable_leaf"],
        })
    return {
        **{k: v for k, v in stats.items() if k != "resident_physical_slot_ids"},
        "resident_slot_intervals": intervals(stats["resident_physical_slot_ids"]),
        "path_nodes": path,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--condition", choices=("E", "F"), required=True)
    parser.add_argument("--mode", choices=("off", "on"), required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    raw_fixture, _ = d.d.build_fixture()
    fixture = d.d.prepare_history_fixture(
        raw_fixture, continuous_history=args.condition == "F", checkpoint_on_finish=True
    )
    r0 = next(row for row in fixture if row["client"] == 0 and row["round"] == 0)
    r1 = next(row for row in fixture if row["client"] == 0 and row["round"] == 1)
    specs = [
        {"client": 0, "kind": "r0-prompt", "tokens": r0["prompt"]},
        {"client": 0, "kind": "r0-finished", "tokens": r0["prompt"] + r0["output"][:-1]},
        {"client": 0, "kind": "r1-prompt", "tokens": r1["prompt"]},
        {"client": 0, "kind": "r1-finished", "tokens": r1["prompt"] + r1["output"][:-1]},
    ]
    replay = json.loads(args.replay.read_text())
    snap_before = next(
        x for x in replay["snapshots"] if x["send_position"] == 40 and x["stage"] == "pre_pressure"
    )
    snap_after = next(
        x for x in replay["snapshots"]
        if x["send_position"] == 40 and x["stage"] == "after_finished_checkpoint_and_release"
    )
    result = {
        "condition": args.condition,
        "mode": args.mode,
        "rule_observation": replay["requests"][40]["match_end_mru"],
        "stages": {},
    }
    slot_sets = {}
    for label, snap in (("before_match", snap_before), ("after_checkpoint_release", snap_after)):
        analysis = d.analyze_windows(snap, specs, d.d.WINDOW)
        endpoints = {
            name: describe_endpoint(snap, analysis, f"c00:{name}")
            for name in ("r0-prompt", "r0-finished", "r1-prompt", "r1-finished")
        }
        slot_sets[label] = {
            name: set(analysis["per_endpoint"][f"c00:{name}"]["resident_physical_slot_ids"])
            for name in endpoints
        }
        result["stages"][label] = {
            "endpoints": endpoints,
            "allocator": snap["allocator"],
            "tree_ledger": snap["tree_ledger"],
            "capacity_conservation": snap["capacity_conservation"],
            "unique_slots_shared_by_all_c00_endpoints": analysis[
                "resident_slots_shared_by_multiple_endpoints"
            ],
        }
    for stage, sets in slot_sets.items():
        r0_union = sets["r0-prompt"] | sets["r0-finished"]
        r1_union = sets["r1-prompt"] | sets["r1-finished"]
        result["stages"][stage]["r0_r1_window_comparison"] = {
            "r0_prompt_window_slots": len(sets["r0-prompt"]),
            "r0_finished_window_slots": len(sets["r0-finished"]),
            "r0_prompt_finished_shared_slots": len(
                sets["r0-prompt"] & sets["r0-finished"]
            ),
            "r0_window_union_slots": len(r0_union),
            "r1_prompt_window_slots": len(sets["r1-prompt"]),
            "r1_finished_window_slots": len(sets["r1-finished"]),
            "r1_prompt_finished_shared_slots": len(
                sets["r1-prompt"] & sets["r1-finished"]
            ),
            "r1_window_union_slots": len(r1_union),
            "r0_slots_outside_r1_windows": len(r0_union - r1_union),
            "r0_slots_still_needed_by_r1": len(r0_union & r1_union),
            "r0_window_slot_intervals": intervals(r0_union),
            "r1_window_slot_intervals": intervals(r1_union),
        }
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
