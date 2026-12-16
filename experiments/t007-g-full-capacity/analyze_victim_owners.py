#!/usr/bin/env python3
"""Match evicted edge hashes to deterministic generated-output segments."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "t007_d_driver", ROOT / "experiments/t007-d-equal-budget/run_t007_d.py"
)
d = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = d
spec.loader.exec_module(d)


def token_hash(tokens):
    return hashlib.sha256(",".join(map(str, tokens)).encode()).hexdigest()[:16]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    raw, _ = d.build_fixture()
    fixture = d.prepare_history_fixture(
        raw, continuous_history=data["condition"] == "F", checkpoint_on_finish=True
    )[: data["requests_replayed"]]
    owners = {}
    for item in fixture:
        suffix = item["output"][:-1]
        owners.setdefault(token_hash(suffix), []).append({
            "client": item["client"], "round": item["round"],
            "send_position": item["send_position"],
            "segment": "non-speculative-forwarded-output-255",
            "matches_edge_length": len(suffix),
        })
    rows = []
    for victim in data.get("direct_victim_events", []):
        node = victim["victim_before"]
        matches = owners.get(node["edge_token_hash"], [])
        if not matches:
            continue
        rows.append({
            "send_position_evicted": victim["send_position"],
            "evicting_client": victim["client"],
            "walk_component": victim.get("walk_component"),
            "node_id": node["node_id"], "edge_len": node["edge_len"],
            "edge_sha256_prefix": node["edge_token_hash"],
            "full_slots": len(node["full"] or []),
            "swa_slots": len(node["swa"] or []),
            "historical_output_owners": matches,
            "lock_state": {"full": node["full_lock"], "swa": node["swa_lock"]},
        })
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "input": str(args.input), "condition": data["condition"],
        "matched_evicted_output_edges": rows,
        "method": "exact SHA-256 prefix equality between Inspector edge tokens and fixture output[:-1]; tokens are not emitted",
    }, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
