#!/usr/bin/env python3
"""Report decisive facts from a bounded T019.2 r3j L3 diagnostic."""

import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
summary = json.loads((root / "summary.json").read_text())
for arm in ("prime", "restore"):
    print(f"[{arm}]")
    for item in summary[arm]["passes"]:
        print(
            item.get("label"),
            "prompt=",
            item.get("prompt_tokens"),
            "cached=",
            item.get("cached_tokens"),
            "output=",
            item.get("output_ids"),
        )
    print("log=", summary[arm]["log"])
print("manifest=", summary["manifest"])
print("correctness=", summary["correctness"])
print("verdict=", summary["verdict"])
restore_log = (root / "restore" / "restore.log").read_text(errors="replace")
for needle in (
    "evt=prefetch_issued",
    "evt=extent_read",
    "evt=prefetch_revoke",
    "storage_hit=0",
    "prefetch_io_finished",
    "prefetch_finalize",
    "restore_recompute",
):
    print(f"restore-log {needle!r}: {restore_log.count(needle)}")
    if needle in restore_log:
        line = next(line for line in restore_log.splitlines() if needle in line)
        print(line[:1000])
