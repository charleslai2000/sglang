#!/usr/bin/env python3
"""Summarise the match-chain dumps written by SGLANG_DIAG_DUMP_PAGES.

Each line records one prefix match with ``device_n``, the last four matched
device indices and, for every node from ``best_match_node`` to the root, the
key length, the device/host value lengths and the first/last device index. The
summary flags nodes whose device value and host value disagree in length and
reports which node owns the final matched slot, which is what decides whether a
restored attempt binds a slot the promotion never wrote. Read-only.
"""

from __future__ import annotations

import argparse
import json
import os


def summarise(record):
    tail = record.get("device_tail") or []
    last = tail[-1] if tail else None
    owner = None
    for row in record.get("chain") or []:
        value_n = row.get("kv_value_n", 0)
        last_v = row.get("kv_value_last")
        if value_n and last_v is not None and last is not None:
            if last_v == last:
                owner = row
                break
            # Contiguity check only needs the last element of each node.
    return {
        "last_slot": last,
        "owner": owner,
        "host_hit": record.get("host_hit_length"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", required=True)
    args = ap.parse_args()

    path = os.path.join(args.dump, "match-chain.jsonl")
    if not os.path.exists(path):
        raise SystemExit(f"missing {path}")
    records = [json.loads(line) for line in open(path) if line.strip()]
    print(f"{len(records)} matches")

    for index, record in enumerate(records):
        info = summarise(record)
        print(
            f"\nmatch {index}: device_n={record.get('device_n')} tail={record.get('device_tail')} "
            f"host_hit={record.get('host_hit_length')} swa_host_hit={record.get('swa_host_hit_length')}"
        )
        for row in record.get("chain") or []:
            mismatch = ""
            if row.get("kv_value_n") != row.get("kv_host_n"):
                mismatch = "  <-- value/host length differ"
            flag = " OWNER" if info["owner"] is row else ""
            print(
                f"  node={row['node']:6d} key={row['key_len']:5d} "
                f"kv_value_n={row.get('kv_value_n')} kv_host_n={row.get('kv_host_n')} "
                f"kv_value_last={row.get('kv_value_last')} kv_host_last={row.get('kv_host_last')} "
                f"swa_value_n={row.get('swa_value_n')} swa_host_n={row.get('swa_host_n')} "
                f"evicted={row.get('evicted')}{mismatch}{flag}"
            )


if __name__ == "__main__":
    main()
