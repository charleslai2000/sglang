#!/usr/bin/env python3
"""Compactly join GPU pressure request records to native Scheduler logs."""

from __future__ import annotations

import argparse
import ast
import json
import re
from collections import Counter
from pathlib import Path


MATCH = re.compile(
    r"Experimental endpoint accepted match rid=(\S+) full=(\d+) joint=(\d+) node=(\S+)"
)
REJECT = re.compile(
    r"Experimental endpoint match rejected rid=(\S+) full=(\d+) joint=(\d+) "
    r"node=(\S+) reason=(\S+)"
)
HANDOFF = re.compile(
    r"Experimental endpoint protection handoff rid=(\S+) .*?records=(\d+) "
    r"full_protected=(\d+) swa_protected=(\d+)"
)
VICTIM = re.compile(
    r"Experimental joint_lru victim component=(\w+) node=(\d+) "
    r"native_eligible=true path=(None|\([^)]*\)) full_value_len=(\w+) "
    r"children=(\w+) reclaimed_tokens=(\{[^}]*\}) reclaimed_bytes=(\d+) "
    r"target_bytes=(\d+)"
)
RUNNING = re.compile(r"#running-req:\s*(\d+), #queue-req:\s*(\d+)")
QUEUE = re.compile(r"#queue-req:\s*(\d+)")
DECODE = re.compile(
    r"Decode batch, #running-req: (\d+), #full token: (\d+), .*?"
    r"#window_1023 token: (\d+)"
)
PREFILL = re.compile(
    r"Prefill batch, #new-seq: (\d+), #new-token: (\d+), #cached-token: (\d+)"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pressure_json", type=Path)
    parser.add_argument("server_log", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    pressure = json.loads(args.pressure_json.read_text())
    lines = args.server_log.read_text(errors="replace").splitlines()
    matches = {}
    rejected = {}
    handoffs = {}
    victims = []
    running_peak = queued_peak = 0
    full_window_peak_bytes = 0
    prefill_batches = Counter()
    decode_batches = Counter()
    for line in lines:
        if match := MATCH.search(line):
            matches.setdefault(match.group(1), []).append({
                "full": int(match.group(2)),
                "joint": int(match.group(3)),
                "node": match.group(4),
            })
        if reject := REJECT.search(line):
            rejected.setdefault(reject.group(1), []).append(reject.group(5))
        if handoff := HANDOFF.search(line):
            handoffs[handoff.group(1)] = {
                "records": int(handoff.group(2)),
                "full_protected_handoff": int(handoff.group(3)),
                "swa_protected_handoff": int(handoff.group(4)),
            }
        if victim := VICTIM.search(line):
            victims.append(
                {
                    "component": victim.group(1),
                    "node": int(victim.group(2)),
                    "path": None if victim.group(3) == "None" else ast.literal_eval(victim.group(3)),
                    "full_value_len": victim.group(4),
                    "children": victim.group(5),
                    "reclaimed_tokens": ast.literal_eval(victim.group(6)),
                    "reclaimed_bytes": int(victim.group(7)),
                    "target_bytes": int(victim.group(8)),
                }
            )
        if counts := RUNNING.search(line):
            running_peak = max(running_peak, int(counts.group(1)))
            queued_peak = max(queued_peak, int(counts.group(2)))
        if queued := QUEUE.search(line):
            queued_peak = max(queued_peak, int(queued.group(1)))
        if prefill := PREFILL.search(line):
            prefill_batches[f"seq={prefill.group(1)},new={prefill.group(2)}"] += 1
        if decode := DECODE.search(line):
            running_peak = max(running_peak, int(decode.group(1)))
            decode_batches[decode.group(1)] += 1
            full_window_peak_bytes = max(
                full_window_peak_bytes,
                int(decode.group(2)) * 8192 + int(decode.group(3)) * 163840,
            )

    result = {
        "request_id_joined": len(matches),
        "handoff_records_joined": len(handoffs),
        "native_joint_victims": len(victims),
        "victims_by_component": dict(Counter(item["component"] for item in victims)),
        "victim_reclaimed_bytes": sum(item["reclaimed_bytes"] for item in victims),
        "representative_victims": [
            item
            for item in (
                next((row for row in victims if row["component"] == "FULL"), None),
                next((row for row in victims if row["component"] == "WINDOW_1023"), None),
                max(victims, key=lambda row: row["reclaimed_bytes"], default=None),
            )
            if item is not None
        ],
        "active_peak_from_scheduler_logs": running_peak,
        "queue_peak_from_scheduler_logs": queued_peak,
        "prefill_logged_batch_counts": dict(prefill_batches),
        "decode_logged_batch_counts_by_active_size": dict(decode_batches),
        "peak_decode_resident_full_swa_bytes": full_window_peak_bytes,
        "conditions": {},
    }
    for condition, value in pressure.items():
        rounds = []
        for round_data in value["rounds"]:
            records = round_data["records"]
            attempts = [matches.get(item["rid"], []) for item in records]
            rejected_attempts = [rejected.get(item["rid"], []) for item in records]
            first_matches = [rows[0] if rows else None for rows in attempts]
            final_matches = [rows[-1] if rows else None for rows in attempts]
            complete = [item for item in first_matches if item is not None]
            handoff_rows = [handoffs.get(item["rid"]) for item in records]
            rounds.append(
                {
                    "round": round_data["round"],
                    "requests": len(records),
                    "fixture_prompt_hash_verified_by_runner": all(
                        item["fixture_prompt_sha256"]
                        and item["submitted_prompt_sha256"]
                        for item in records
                    ),
                    "submitted_matches_fixture": sum(
                        bool(item["submitted_matches_fixture"]) for item in records
                    ),
                    "oracle_tokens": round_data["oracle_tokens"],
                    "api_cached_tokens": round_data["cached_tokens"],
                    "full_tokens": sum(item["full"] for item in complete),
                    "joint_tokens": sum(item["joint"] for item in complete),
                    "joined_matches": len(complete),
                    "accepted_match_attempts": sum(len(rows) for rows in attempts),
                    "reaccepted_requests": sum(len(rows) > 1 for rows in attempts),
                    "rejected_match_candidates": sum(
                        len(rows) for rows in rejected_attempts
                    ),
                    "requests_with_rejected_matches": sum(
                        bool(rows) for rows in rejected_attempts
                    ),
                    "rejections_by_reason": dict(
                        Counter(reason for rows in rejected_attempts for reason in rows)
                    ),
                    "final_full_tokens": sum(
                        item["full"] for item in final_matches if item is not None
                    ),
                    "final_joint_tokens": sum(
                        item["joint"] for item in final_matches if item is not None
                    ),
                    "oracle_full_joint_equal_requests": sum(
                        match is not None
                        and match["full"] == record["oracle_tokens"]
                        and match["joint"] == record["oracle_tokens"]
                        for record, match in zip(records, first_matches)
                    ),
                    "final_oracle_full_joint_equal_requests": sum(
                        match is not None
                        and match["full"] == record["oracle_tokens"]
                        and match["joint"] == record["oracle_tokens"]
                        for record, match in zip(records, final_matches)
                    ),
                    "handoff_records_peak": max(
                        (item["records"] for item in handoff_rows if item), default=0
                    ),
                    "full_protected_handoff_peak": max(
                        (item["full_protected_handoff"] for item in handoff_rows if item), default=0
                    ),
                    "swa_protected_handoff_peak": max(
                        (item["swa_protected_handoff"] for item in handoff_rows if item), default=0
                    ),
                }
            )
        result["conditions"][condition] = {
            "requests": value["requests"],
            "rounds": rounds,
        }
    encoded = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded)
    print(encoded)


if __name__ == "__main__":
    main()
