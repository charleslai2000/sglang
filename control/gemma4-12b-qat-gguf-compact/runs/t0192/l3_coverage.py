#!/usr/bin/env python3
"""Report whether one Extent namespace covers an exact prompt's durable keys.

Exit 0 only when every Full prompt hash and every hash in the final SWA window
is present in the published manifest.  Used by run-r3.sh as a *drain* predicate
(the L3 write pipeline runs far behind the last request) and by the prime
analyzer as the strict coverage gate, so both use one definition.

The prompt hashes must be reconstructed exactly as the server does: leading BOS
plus the deterministic filler, chained through ``compute_node_hash_values``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from array import array

from sglang.srt.mem_cache.storage.extent.extent_metadata import read_manifest
from sglang.srt.mem_cache.utils import compute_node_hash_values

SWA_WINDOW = 1024


class _HashNode:
    def __init__(self, key, parent=None, hashes=None):
        self.key = key
        self.parent = parent
        self.hash_value = hashes


def find_manifest(extent_dir: str) -> str:
    names = sorted(
        (n for n in os.listdir(extent_dir) if n.endswith(".manifest")),
        key=lambda n: os.path.getmtime(os.path.join(extent_dir, n)),
    )
    if not names:
        raise FileNotFoundError(f"no .manifest under {extent_dir}")
    return os.path.join(extent_dir, names[-1])


def load_prompt_builder(probe_path: str):
    spec = importlib.util.spec_from_file_location("t016_l3_probe", probe_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure(extent_dir: str, target: int, probe_path: str) -> dict:
    manifest_path = find_manifest(extent_dir)
    manifest = read_manifest(manifest_path)
    keys = {e.storage_key.decode("utf-8") for e in manifest.entries}

    full_entries = [e for e in manifest.entries if e.component == 0]
    if not full_entries:
        return {
            "manifest_path": manifest_path,
            "entries": len(manifest.entries),
            "pass": False,
            "reason": "manifest has no Full (component 0) entries",
        }
    # <64-hex page hash><config suffix>; SWA uses <64-hex><.swa><config suffix>.
    suffix = full_entries[0].storage_key.decode("utf-8")[64:]

    probe = load_prompt_builder(probe_path)
    ids = probe.exact_prompt_tokens(target)
    root = _HashNode(array("q"), hashes=[])
    hashes = compute_node_hash_values(_HashNode(array("q", ids), root), 1)

    full_keys = [h + suffix for h in hashes]
    window_start = max(0, len(ids) - SWA_WINDOW)
    swa_keys = [h + ".swa" + suffix for h in hashes[window_start:]]
    full_hits = [i for i, k in enumerate(full_keys) if k in keys]
    swa_hits = [i for i, k in enumerate(swa_keys) if k in keys]

    def ranges(idx):
        out = []
        for i in idx:
            if out and i == out[-1][1] + 1:
                out[-1][1] = i
            else:
                out.append([i, i])
        return out

    report = {
        "manifest_path": manifest_path,
        "manifest_bytes": os.path.getsize(manifest_path),
        "checkpoint_lsn": manifest.checkpoint_lsn,
        "entries": len(manifest.entries),
        "target_tokens": len(ids),
        "component_entries": {
            str(c): sum(1 for e in manifest.entries if e.component == c)
            for c in sorted({e.component for e in manifest.entries})
        },
        "full_keys": len(full_keys),
        "full_hits": len(full_hits),
        "full_missing_ranges": ranges(
            [i for i in range(len(full_keys)) if i not in set(full_hits)]
        ),
        "swa_window_start": window_start,
        "swa_window_keys": len(swa_keys),
        "swa_window_hits": len(swa_hits),
        "swa_missing_ranges": ranges(
            [window_start + i for i in range(len(swa_keys)) if i not in set(swa_hits)]
        ),
    }
    report["complete"] = (
        len(full_hits) == len(full_keys)
        and len(swa_hits) == len(swa_keys)
        and bool(full_keys)
    )
    report["pass"] = report["complete"]
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extent", required=True)
    parser.add_argument("--target", type=int, required=True)
    parser.add_argument("--probe", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    try:
        report = measure(args.extent, args.target, args.probe)
    except Exception as exc:  # missing/degraded artifacts are "not complete"
        report = {"pass": False, "error": f"{type(exc).__name__}: {exc}"}
    text = json.dumps(report, indent=2)
    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        with open(args.out, "w") as handle:
            handle.write(text + "\n")
    print(text)
    return 0 if report.get("pass") else 1


if __name__ == "__main__":
    sys.exit(main())
