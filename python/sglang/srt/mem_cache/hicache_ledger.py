"""Opt-in capacity ledger for HiCache host-backup and restore decisions.

Enabled only when ``SGLANG_HICACHE_LEDGER`` points at a file; every record is one
JSON line. The point is to answer, for a specific request, why a host backup or an
L3 restore did not happen: how much was asked for, how much the pool could hand
out, how much could be evicted, how much is pinned, and which branch dropped it.

This is a diagnostic, not a control path: it never changes a decision and is off
by default.
"""

from __future__ import annotations

import json
import os
import threading
import time

_LOCK = threading.Lock()


def enabled() -> bool:
    return bool(os.environ.get("SGLANG_HICACHE_LEDGER"))


def path() -> str | None:
    return os.environ.get("SGLANG_HICACHE_LEDGER")


def record(event: str, **fields) -> None:
    target = path()
    if not target:
        return
    payload = {"ts_ms": int(time.time() * 1000), "evt": event}
    payload.update(fields)
    line = json.dumps(payload, default=str)
    with _LOCK:
        with open(target, "a") as handle:
            handle.write(line + "\n")


def pool_snapshot(cache, component: str) -> dict:
    """Free / evictable / locked / reserve numbers for one component's pools."""
    snapshot: dict[str, object] = {}
    try:
        controller = cache.cache_controller
        group = getattr(controller, "mem_pool_host", None)
        if group is not None:
            try:
                snapshot["pool_host_avail"] = int(group.available_size())
            except Exception:  # noqa: BLE001 - snapshot must never raise
                snapshot["pool_host_avail"] = None
            for name, getter in (
                ("host_writeback_reserve", "writeback_reserve"),
                ("host_writeback_margin", "writeback_margin"),
            ):
                fn = getattr(group, getter, None)
                if fn is None:
                    continue
                try:
                    snapshot[name] = int(fn())
                except Exception:  # noqa: BLE001
                    snapshot[name] = None
    except Exception:  # noqa: BLE001
        pass
    try:
        allocator = cache.token_to_kv_pool_allocator
        if hasattr(allocator, "swa_available_size"):
            snapshot["swa_device_free"] = int(allocator.swa_available_size())
            snapshot["swa_device_size"] = int(getattr(allocator, "size_swa", 0))
        else:
            snapshot["device_free"] = int(allocator.available_size())
            snapshot["device_size"] = int(getattr(allocator, "size_full", 0))
        snapshot["full_device_free"] = int(allocator.available_size())
        snapshot["full_device_size"] = int(getattr(allocator, "size_full", 0))
    except Exception:  # noqa: BLE001
        pass
    try:
        tree = cache.tree_core
        if hasattr(tree, "swa_evictable_size"):
            snapshot["swa_device_evictable"] = int(tree.swa_evictable_size())
        snapshot["full_device_evictable"] = int(tree.full_evictable_size())
    except Exception:  # noqa: BLE001
        pass
    snapshot["component"] = component
    return snapshot
