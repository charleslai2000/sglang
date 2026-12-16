#!/usr/bin/env python3
"""Offline exact trie/window capacity bounds from the frozen E/F fixture."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments/t007-d-equal-budget"))
spec = importlib.util.spec_from_file_location(
    "t007_d_driver", ROOT / "experiments/t007-d-equal-budget/run_t007_d.py"
)
d = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = d
spec.loader.exec_module(d)

FULL_BYTES_PER_TOKEN = 8192
SWA_BYTES_PER_TOKEN = 163840
BASE_BUDGET = 15_917_293_568
FULL_BASE = 893_429
SWA_BASE = 52_480
FULL_COUNTERFACTUAL = 1_123_829


def lcp(a: list[int], b: list[int]) -> int:
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return i


def full_trie_slots(sequences: list[list[int]]) -> int:
    ordered = sorted(sequences)
    return sum(len(seq) - (lcp(ordered[i - 1], seq) if i else 0)
               for i, seq in enumerate(ordered))


def lcp_rmq(ordered: list[list[int]]):
    adjacent = [lcp(ordered[i], ordered[i + 1]) for i in range(len(ordered) - 1)]
    table = [adjacent]
    k = 1
    while (1 << k) <= len(adjacent):
        prev = table[-1]
        step = 1 << (k - 1)
        table.append([min(prev[i], prev[i + step])
                      for i in range(len(adjacent) - (1 << k) + 1)])
        k += 1

    def query(left: int, right: int) -> int:
        # LCP(sequence[left], sequence[right]), left < right.
        start, end = left, right
        width = end - start
        k = width.bit_length() - 1
        return min(table[k][start], table[k][end - (1 << k)])

    return query


def dual_window_union(endpoints: list[list[int]], window: int) -> int:
    """Count unique trie-token positions covered by any endpoint's last W tokens."""
    ordered = sorted(endpoints)
    query = lcp_rmq(ordered)
    starts = [max(0, len(s) - window) for s in ordered]
    count = 0
    for depth in range(max(map(len, ordered))):
        eligible = [i for i, seq in enumerate(ordered)
                    if starts[i] <= depth < len(seq)]
        if not eligible:
            continue
        count += 1
        for left, right in zip(eligible, eligible[1:]):
            if query(left, right) < depth + 1:
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    fixture, _ = d.build_fixture()
    geometry = d.model_kv_geometry()
    if geometry["full_bytes_per_token"] != FULL_BYTES_PER_TOKEN or geometry["swa_bytes_per_token"] != SWA_BYTES_PER_TOKEN:
        raise AssertionError(f"frozen byte geometry differs from production config: {geometry}")
    conditions = {
        name: d.prepare_history_fixture(
            fixture, continuous_history=(name == "F"), checkpoint_on_finish=True
        ) for name in ("E", "F")
    }
    output = {
        "source_fixture": str(d.M06_HASHES),
        "production_model_kv_geometry": geometry,
        "capacity_alignment": {"page_size": d.PAGE, "token_alignment": 1},
        "geometry_bytes_per_token": {"full": FULL_BYTES_PER_TOKEN, "swa": SWA_BYTES_PER_TOKEN},
        "budgets": {
            "T007_F_capacity_pair_bytes": FULL_BASE * FULL_BYTES_PER_TOKEN + SWA_BASE * SWA_BYTES_PER_TOKEN,
            "original_equal_byte_budget": BASE_BUDGET,
            "high_full_counterfactual_bytes": FULL_COUNTERFACTUAL * FULL_BYTES_PER_TOKEN + SWA_BASE * SWA_BYTES_PER_TOKEN,
            "high_full_counterfactual_over_budget": FULL_COUNTERFACTUAL * FULL_BYTES_PER_TOKEN + SWA_BASE * SWA_BYTES_PER_TOKEN - BASE_BUDGET,
        },
        "conditions": {},
    }
    for name, rows in conditions.items():
        latest = {}
        round_rows = []
        event_rows = []
        for item in rows:
            latest[item["client"]] = item
            is_round_boundary = item["client"] == 39
            is_focus_send = 695 <= item["send_position"] <= 705
            if not is_round_boundary and not is_focus_send:
                continue
            if len(latest) != 40:
                continue
            finished = [v["prompt"] + v["output"][:-1] for v in latest.values()]
            endpoints = [v["prompt"] for v in latest.values()] + finished
            full_slots = full_trie_slots(finished)
            swa_slots = dual_window_union(endpoints, d.WINDOW)
            input_peak = max(len(v["prompt"]) for v in latest.values())
            point = {
                "send_position": item["send_position"], "client": item["client"],
                "current_round": item["round"],
                "latest_client_round_min": min(v["round"] for v in latest.values()),
                "latest_client_round_max": max(v["round"] for v in latest.values()),
                "full_finished_trie_unique_tokens": full_slots,
                "dual_prompt_finished_swa_window_unique_tokens": swa_slots,
                "max_single_prompt_extend_tokens": input_peak,
                "conservative_full_instantaneous_bound": full_slots + input_peak + d.OUTPUT_LEN,
                "conservative_swa_instantaneous_bound": swa_slots + min(d.WINDOW, input_peak + d.OUTPUT_LEN) + d.PAGE,
                "full_workset_bytes": full_slots * FULL_BYTES_PER_TOKEN,
                "swa_workset_bytes": swa_slots * SWA_BYTES_PER_TOKEN,
                "combined_workset_bytes": full_slots * FULL_BYTES_PER_TOKEN + swa_slots * SWA_BYTES_PER_TOKEN,
                "combined_workset_plus_conservative_extra_bytes": (
                    (full_slots + input_peak + d.OUTPUT_LEN) * FULL_BYTES_PER_TOKEN
                    + (swa_slots + min(d.WINDOW, input_peak + d.OUTPUT_LEN) + d.PAGE) * SWA_BYTES_PER_TOKEN
                ),
            }
            if is_round_boundary and point["latest_client_round_min"] == point["latest_client_round_max"]:
                round_rows.append(point)
            if is_focus_send:
                event_rows.append(point)
        output["conditions"][name] = {"rounds": round_rows, "send695_705": event_rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
