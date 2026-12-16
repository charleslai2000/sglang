#!/usr/bin/env python3
"""Reduce focused T007-G path/victim evidence to a compact causal report."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def state_by_id(path):
    return {int(row["node_id"]): row for row in (path or []) if row.get("present")}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--send", type=int, default=699)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    obs = next(row for row in data["causal_observations"] if row["send_position"] == args.send)
    old_path = state_by_id(obs.get("previous_finish_path_after_release"))
    current_path = state_by_id(obs.get("prior_finish_path_before_match"))
    changed = {}
    for node_id, before in old_path.items():
        after = current_path.get(node_id)
        loss = {}
        for component in ("full", "swa"):
            before_values = before.get(component)
            after_values = after.get(component) if after else None
            if before_values is not None and (after_values is None or len(after_values) < len(before_values)):
                loss[component] = {
                    "before_tokens": len(before_values),
                    "after_tokens": 0 if after_values is None else len(after_values),
                    "physical_slots_changed": after_values is not None and before_values != after_values,
                }
        if loss or after is None or before.get("edge_token_hash") != after.get("edge_token_hash"):
            changed[str(node_id)] = {
                "edge_len_before": before.get("edge_len"),
                "edge_len_before_match": None if after is None else after.get("edge_len"),
                "edge_hash_before": before.get("edge_token_hash"),
                "edge_hash_before_match": None if after is None else after.get("edge_token_hash"),
                "full_lock_before_release": before.get("full_device_lock"),
                "swa_lock_before_release": before.get("swa_device_lock"),
                "full_lock_before_match": None if after is None else after.get("full_device_lock"),
                "swa_lock_before_match": None if after is None else after.get("swa_device_lock"),
                "lost": loss,
            }
    changed_ids = {int(node) for node in changed}
    prior_send = obs.get("previous_send_position")
    if prior_send is None:
        prior_send = 40 * max(0, int(obs["round"]) - 1) + int(obs["client"])
    direct = []
    for victim in data.get("direct_victim_events", []):
        info = victim["victim_before"]
        if prior_send < victim["send_position"] < args.send and info["node_id"] in changed_ids:
            before_ledger = victim["ledger_before"]
            after_ledger = victim["ledger_after"]
            direct.append({
                "send_position": victim["send_position"], "client": victim["client"],
                "eviction_walk_step_index": victim.get("eviction_walk_step_index"),
                "walk_component": victim.get("walk_component"),
                "existing_finished_endpoint_owners": victim.get("existing_finished_endpoint_owners", []),
                "node_id": info["node_id"], "parent": info["parent"],
                "children": info["children"],
                "effective_priority": info.get("effective_priority"),
                "full_tokens": len(info["full"] or []), "swa_tokens": len(info["swa"] or []),
                "full_lock": info["full_lock"], "swa_lock": info["swa_lock"],
                "ledger_before": victim["ledger_before"],
                "ledger_after": victim["ledger_after"],
                "ledger_release": {
                    key: before_ledger[key] - after_ledger[key]
                    for key in before_ledger
                },
                "tracker_after": victim["tracker_after"],
                "tracker_delta": victim.get("tracker_delta"),
            })
    internal_swa = []
    for step in data.get("victim_steps", []):
        selected = step.get("swa_selected_before")
        if (selected and prior_send < step["send_position"] < args.send
                and selected["node_id"] in changed_ids):
            internal_swa.append({
                "send_position": step["send_position"], "client": step["client"],
                "node_id": selected["node_id"], "parent": selected["parent"],
                "children": selected["children"], "effective_priority": selected["effective_priority"],
                "full_tokens": len(selected["full"] or []),
                "swa_tokens": len(selected["swa"] or []),
                "full_lock": selected["full_lock"], "swa_lock": selected["swa_lock"],
                "tracker_delta": step["tracker_delta"],
                "inline_tombstone": step.get("swa_inline_tombstone"),
            })
    cause = "UNKNOWN"
    full_loss_ids = {int(node) for node, row in changed.items() if "full" in row["lost"]}
    swa_loss_ids = {int(node) for node, row in changed.items() if "swa" in row["lost"]}
    is_full_walk = lambda value: str(value).lower().endswith("full")
    is_swa_walk = lambda value: str(value).lower().endswith("swa")
    full_path_full_walk = any(
        row["node_id"] in full_loss_ids and is_full_walk(row.get("walk_component"))
        for row in direct
    )
    if full_path_full_walk:
        cause = "Full-active-leaf-eviction-on-prior-Full-path; SWA-value-loss-is-leaf-cascade"
    elif any(
        row["node_id"] in full_loss_ids
        and is_swa_walk(row.get("walk_component"))
        and row.get("ledger_release", {}).get("ComponentType.FULL", 0) > 0
        for row in direct
    ):
        cause = "Full-path-loss-by-SWA-triggered-leaf-cascade"
    elif any(
        row["node_id"] in swa_loss_ids and is_full_walk(row.get("walk_component"))
        for row in direct
    ):
        cause = "SWA-window-loss-by-Full-triggered-leaf-cascade"
    elif any(row["node_id"] in swa_loss_ids and is_swa_walk(row.get("walk_component")) for row in direct) or any(
        row["node_id"] in swa_loss_ids for row in internal_swa
    ):
        cause = "direct-SWA-active-eviction-on-prior-window-path"
    report = {
        "source": str(args.input), "condition": data["condition"],
        "first_reaccess": {
            "send_position": args.send, "client": obs["client"], "round": obs["round"],
            "prior_successful_send": prior_send,
            "oracle": obs["oracle_tokens"], "full_hit": obs["full_hit_tokens"],
            "joint_hit": obs["joint_prefix_tokens"],
            "prior_finish_node_after_release": obs.get("previous_finish_node_state_after_release"),
        },
        "changed_prior_path_nodes": changed,
        "intersecting_full_leaf_victims": direct,
        "intersecting_swa_cursor_victims": internal_swa,
        "causal_verdict": cause,
        "capacity_events_between_prior_release_and_reaccess": [
            {k: e.get(k) for k in ("send_position", "client", "round", "demand_full_tokens",
                                   "demand_window_tokens", "full_available_before", "swa_available_before",
                                   "full_shortfall_tokens", "swa_shortfall_tokens", "full_evicted_tokens",
                                   "window_evicted_tokens", "full_available_after", "swa_available_after")}
            for e in data.get("capacity_events", [])
            if prior_send < e["send_position"] < args.send
        ],
        "evidence_scope": "serial deterministic CPU replay; victim-to-path linkage only where node identity and component loss directly intersect",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
