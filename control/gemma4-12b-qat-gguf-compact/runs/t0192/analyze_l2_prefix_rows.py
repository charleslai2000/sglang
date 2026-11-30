#!/usr/bin/env python3
"""Compare the KV bound to a request's final prefix position across passes.

``SGLANG_DIAG_DUMP_PAGES`` (see ``mem_cache/allocation.py::_diag_dump_prefix_rows``)
appends one JSON line per extend request whose matched prefix is at least 1,024
tokens:

  prefix_len   matched prefix length
  slot         device slot bound to the final prefix position
  written      last four entries actually written into ``req_to_token``
  expected     last four matched slot ids
  full_k/full_v/swa_k/swa_v   raw uint8 KV of that slot per component

The lines are in request order, so in a probe run the first line for a given
``prefix_len`` is the device-resident pass and later ones are restored passes.
Byte equality of ``full_k``/``full_v``/``swa_k``/``swa_v`` between them is the
direct test of whether a restored prefix binds the final position to the KV its
match reported. Read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os


def _digest(values):
    if not values:
        return None
    return hashlib.sha256(bytes(int(v) & 0xFF for v in values)).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()

    path = os.path.join(args.dump, "prefix-rows.jsonl")
    if not os.path.exists(path):
        raise SystemExit(f"missing {path}")
    rows = [json.loads(line) for line in open(path) if line.strip()]

    by_len = {}
    for row in rows:
        by_len.setdefault(row["prefix_len"], []).append(row)

    report = {"rows": len(rows), "groups": {}}
    for prefix_len, group in sorted(by_len.items()):
        entries = []
        for index, row in enumerate(group):
            entries.append(
                {
                    "order": index,
                    "slot": row["slot"],
                    "swa_slot": row.get("swa_slot"),
                    "row_matches_match": row["match"],
                    "written": row["written"],
                    "expected": row["expected"],
                    "full_k": _digest(row.get("full_k")),
                    "full_v": _digest(row.get("full_v")),
                    "swa_k": _digest(row.get("swa_k")),
                    "swa_v": _digest(row.get("swa_v")),
                }
            )
        report["groups"][prefix_len] = entries
        print(f"\nprefix_len={prefix_len} ({len(entries)} passes)")
        base = entries[0]
        for entry in entries:
            same = {
                key: (entry[key] == base[key])
                for key in ("full_k", "full_v", "swa_k", "swa_v")
            }
            print(
                f"  pass{entry['order']} slot={entry['slot']:7d} "
                f"swa_slot={entry['swa_slot']} row_ok={entry['row_matches_match']} "
                f"full_k={entry['full_k']} full_v={entry['full_v']} "
                f"swa_k={entry['swa_k']} swa_v={entry['swa_v']} "
                f"same_as_first={same}"
            )

    if args.out:
        with open(args.out, "w") as handle:
            json.dump(report, handle, indent=2)
        print(f"\nwrote {args.out}")

    target = max(by_len) if by_len else None
    if target is not None and len(by_len[target]) > 1:
        first = report["groups"][target][0]
        others = report["groups"][target][1:]
        identical = all(
            all(o[key] == first[key] for key in ("full_k", "full_v", "swa_k", "swa_v"))
            for o in others
        )
        report["final_position_kv_identical"] = identical
        print(f"\nfinal position KV identical across passes: {identical}")


if __name__ == "__main__":
    main()
