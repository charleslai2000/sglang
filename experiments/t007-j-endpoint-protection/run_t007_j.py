#!/usr/bin/env python3
"""Small CPU mechanism replay for adaptive T007-J endpoint protection.

The native cache builder, fixture, Oracle, Rust Inspector and request lifecycle
are imported from the frozen T007-I/D experiments. This file only adds the
online endpoint registry, native split/lock operations, and bounded replay.
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import hashlib
import importlib.util
import json
import mmap
import os
import pickle
import sys
import tempfile
from array import array
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUN_ROOT = Path("/data/tmp/T007/T007-J-20261217")
BASELINE = "041c15e7080a15c8f454229c91590558c8ccb31c"
WINDOW = 1023
PAGE = 1
CLIENTS = 40
LIMIT = 120
FULL_LIMIT = 800
ARENA_TMPDIR = Path("/data/tmp/T007/T007-J-20261217/arena")
_SPARSE_ARENA_POINTERS: set[int] = set()
_SPARSE_ARENA_BACKINGS: list[tuple[Any, mmap.mmap, torch.Tensor]] = []

# Import I rather than copying its native cache setup or verification helpers.
sys.path.insert(0, str(ROOT / "python"))
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ.pop("SGLANG_EXPERIMENTAL_SWA_MATCH_END_MRU_SUPPRESSION", None)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


i = _load_module("t007_i_driver_for_j", ROOT / "experiments/t007-i-joint-lru/run_t007_i.py")
d = i.d
import torch
from sglang.srt.mem_cache.radix_cache import RadixKey
from sglang.srt.mem_cache.kv.memory.arena import KVArena
from sglang.srt.mem_cache.kv.alloc.demand import KVDemand


def _ints(value) -> list[int]:
    if value is None:
        return []
    values = value.tolist() if hasattr(value, "tolist") else value
    return [int(x) for x in values]


def _hash(values) -> str:
    return hashlib.sha256(",".join(map(str, values)).encode()).hexdigest()[:16]


def build_native_cache():
    """Use the production KVArena/ChainAllocator over an exact-size sparse mmap.

    T007-I's 15.9 GB anonymous CPU arena plus fixture/tokenizer RSS exceeds this
    worker's physical RAM. A fresh truncated file is zero-filled by filesystem
    semantics, so this local backing preserves KVArena's zero-initialized byte
    tensor without touching every page. Allocated pages remain ordinary writable
    CPU memory; allocator, sizing, views, Rust TreeCore, and byte geometry are
    unchanged. The mapping/backing references live through cache teardown.
    """
    ARENA_TMPDIR.mkdir(parents=True, exist_ok=True)
    original_empty = torch.empty
    original_initialize = KVArena._initialize
    backing_records = []

    def sparse_aware_empty(*args, **kwargs):
        size = args[0] if args else kwargs.get("size")
        dtype = kwargs.get("dtype", args[1] if len(args) > 1 else None)
        device = kwargs.get("device", args[2] if len(args) > 2 else "cpu")
        if (
            isinstance(size, int)
            and size == i.BYTE_BUDGET - 5_373_952
            and dtype == torch.uint8
            and str(device) == "cpu"
        ):
            backing = tempfile.TemporaryFile(dir=ARENA_TMPDIR)
            backing.truncate(size)
            mapped = mmap.mmap(backing.fileno(), size, access=mmap.ACCESS_WRITE)
            tensor = torch.frombuffer(mapped, dtype=torch.uint8, count=size)
            _SPARSE_ARENA_POINTERS.add(tensor.data_ptr())
            _SPARSE_ARENA_BACKINGS.append((backing, mapped, tensor))
            backing_records.append({"bytes": size, "mode": "fresh sparse mmap"})
            print(json.dumps({"stage": "sparse_arena_backing_created", "bytes": size}), flush=True)
            return tensor
        return original_empty(*args, **kwargs)

    def sparse_aware_initialize(arena, raw):
        if raw.data_ptr() not in _SPARSE_ARENA_POINTERS:
            print(json.dumps({"stage": "arena_initialize_dense_fallback", "bytes": raw.numel()}), flush=True)
            return original_initialize(arena, raw)
        # A newly truncated sparse file reads as zero. Probe the low, middle,
        # and high bytes before any request allocation; then verify writability.
        positions = torch.tensor([0, raw.numel() // 2, raw.numel() - 1], dtype=torch.int64)
        zeros = raw[positions].tolist()
        if zeros != [0, 0, 0]:
            raise AssertionError(f"fresh sparse arena was not zero-filled: {zeros}")
        print(json.dumps({"stage": "sparse_arena_initialize_skipped_full_zero", "bytes": raw.numel()}), flush=True)
        sentinels = torch.tensor([19, 37, 73], dtype=torch.uint8)
        raw[positions] = sentinels
        wrote = raw[positions].tolist()
        raw[positions] = 0
        reset = raw[positions].tolist()
        if wrote != sentinels.tolist() or reset != [0, 0, 0]:
            raise AssertionError("sparse arena byte write/read/reset probe failed")

    torch.empty = sparse_aware_empty
    KVArena._initialize = sparse_aware_initialize
    try:
        print(json.dumps({"stage": "native_builder_enter", "rss_kib": _rss_kib()}), flush=True)
        cache, allocator, runtime = i.build_native_cache()
        print(json.dumps({"stage": "native_builder_return", "rss_kib": _rss_kib()}), flush=True)
    finally:
        torch.empty = original_empty
        KVArena._initialize = original_initialize
    if len(backing_records) != 1:
        raise AssertionError(f"expected one native sparse KVArena backing, got {backing_records}")
    runtime["cpu_arena_backing"] = {
        "mode": "fresh sparse temporary-file mmap",
        "bytes": backing_records[0]["bytes"],
        "zero_initialization_equivalence": "fresh truncated file holes read as zero; sampled low/middle/high bytes were zero",
        "write_read_reset_probe": "passed at low/middle/high arena offsets",
        "production_kv_geometry_and_arena_size_unchanged": True,
        "native_kvarena_and_chain_allocator_unchanged": True,
    }
    return cache, allocator, runtime


def _children(cache, parent) -> list[int]:
    return [int(x) for x in cache.tree_core.get_child_node_ids(parent)]


def route_to_exact_endpoint(cache, tokens: list[int], end: int | None = None):
    """Read a token path without calling match_prefix or perturbing LRU."""
    end = len(tokens) if end is None else end
    if end < 0 or end > len(tokens):
        raise ValueError(f"invalid endpoint {end} for {len(tokens)} tokens")
    core = cache.tree_core
    node = int(cache.root_node_handle())
    offset = 0
    route = []
    while offset < end:
        remaining = end - offset
        candidates = []
        for child in _children(cache, node):
            edge = _ints(core.get_node_token_ids(child))
            if len(edge) <= remaining and edge == tokens[offset : offset + len(edge)]:
                candidates.append((child, edge))
        if len(candidates) != 1:
            return None
        node, edge = candidates[0]
        route.append(
            {
                "node_id": node,
                "start": offset,
                "end": offset + len(edge),
                "edge": edge,
                "full": i._component_values(core, node, d.ComponentType.FULL),
                "swa_marker": i._component_values(core, node, d.ComponentType.SWA),
                "full_lock": core.get_component_device_lock_ref(
                    node, d.ComponentType.FULL
                ),
                "swa_lock": core.get_component_device_lock_ref(
                    node, d.ComponentType.SWA
                ),
            }
        )
        offset += len(edge)
    return {"node_id": node, "route": route, "tokens": tokens[:end]}


def _lru_digest(cache, component) -> dict:
    ids = [int(x) for x in cache.tree_core.get_component_device_lru_node_ids(component)]
    return {"length": len(ids), "sha256": _hash(ids), "head": ids[:4], "tail": ids[-4:]}


def _path_owner_ids(path: dict) -> list[int]:
    return [owner for node in path["route"] for owner in node["full"]]


def _verify_owner_mapping(
    cache, allocator, owner_ids: list[int], *, validate_swa: bool = True
) -> dict:
    if not owner_ids:
        raise AssertionError("endpoint path has no Full owner IDs")
    owner = allocator.full_attn_allocator
    virtual_to_physical = owner.ids.virtual_to_physical.to(torch.int64)
    units = torch.tensor(owner_ids, dtype=torch.int64) // owner.ids.unit_tokens
    if bool((units < 0).any()) or bool((units >= virtual_to_physical.numel() - 1).any()):
        raise AssertionError("endpoint contains an out-of-range Full owner ID")
    physical = owner.ids.translate(torch.tensor(owner_ids, dtype=torch.int64))
    if bool((physical <= 0).any()):
        raise AssertionError("endpoint contains a Full owner without a current mapping")

    if not validate_swa:
        return {
            "owner_tokens": len(owner_ids),
            "owner_ids_sha256": _hash(owner_ids),
            "full_owner_mapping_valid": True,
            "swa_mapping_checked": False,
        }

    window_name = allocator.swa_attn_allocator.sub_pool_name
    rows = allocator.storage.window_ids(
        window_name, torch.tensor(owner_ids, dtype=torch.int64)
    ).to(torch.int64)
    read_map = allocator.id_spaces()[window_name].read_mapping()
    runtime_rows = (
        torch.tensor(owner_ids, dtype=torch.int64)
        if read_map is None
        else read_map[torch.tensor(owner_ids, dtype=torch.int64)]
    )
    p2v = allocator.swa_attn_allocator.ids.physical_to_virtual.to(torch.int64)
    if bool((rows <= 0).any()) or bool((rows >= p2v.numel() - 1).any()):
        raise AssertionError("endpoint maps to a sink/out-of-range SWA physical row")
    if not torch.equal(runtime_rows, rows):
        raise AssertionError("owner read mapping disagrees with current SWA row mapping")
    row_owners = p2v[rows]
    if not torch.equal(row_owners, units):
        raise AssertionError("current SWA physical row is not owned by the Full path")
    return {
        "owner_tokens": len(owner_ids),
        "owner_ids_sha256": _hash(owner_ids),
        "current_swa_rows_sha256": _hash(rows.tolist()),
        "unique_current_swa_rows": len(set(int(x) for x in rows.tolist())),
        "full_owner_mapping_valid": True,
        "swa_mapping_checked": True,
        "read_map_matches_owner": True,
    }


def _path_signature(path: dict) -> dict:
    return {
        "node_ids": [n["node_id"] for n in path["route"]],
        "edge_lengths": [len(n["edge"]) for n in path["route"]],
        "token_sha256": _hash(path["tokens"]),
        "full_owner_ids": _path_owner_ids(path),
        "full_owner_sha256": _hash(_path_owner_ids(path)),
    }


def ensure_window_boundary(cache, allocator, tokens: list[int], end: int) -> dict:
    """Establish [end-window,end) by the public touch_prefix/Rust split path."""
    boundary = max(0, end - WINDOW)
    before = route_to_exact_endpoint(cache, tokens, boundary)
    if before is not None:
        return {
            "boundary": boundary,
            "split_called": False,
            "reason": "already a radix-node boundary",
            "path_node_ids": [n["node_id"] for n in before["route"]],
        }

    whole_before = route_to_exact_endpoint(cache, tokens, end)
    if whole_before is None:
        raise AssertionError(f"endpoint {end} is not a present exact Full path")
    signature_before = _path_signature(whole_before)
    window_tokens = end - boundary
    owner_ids_before_window = signature_before["full_owner_ids"][-window_tokens:]
    if len(owner_ids_before_window) != window_tokens:
        raise AssertionError("pre-split Full path is shorter than the target SWA window")
    mapping_before_window = _verify_owner_mapping(
        cache, allocator, owner_ids_before_window
    )
    full_lru_before = _lru_digest(cache, d.ComponentType.FULL)
    swa_lru_before = _lru_digest(cache, d.ComponentType.SWA)
    key = RadixKey(array("q", tokens[:boundary]), extra_key=None, cache_salt=None)
    cache.touch_prefix(key)
    after = route_to_exact_endpoint(cache, tokens, end)
    boundary_path = route_to_exact_endpoint(cache, tokens, boundary)
    if after is None or boundary_path is None:
        raise AssertionError("native touch_prefix did not leave the exact split boundary")
    signature_after = _path_signature(after)
    if signature_before["full_owner_ids"] != signature_after["full_owner_ids"]:
        raise AssertionError("native split changed Full owner virtual-ID sequence")
    if signature_before["token_sha256"] != signature_after["token_sha256"]:
        raise AssertionError("native split changed endpoint token path")
    mapping = _verify_owner_mapping(
        cache, allocator, signature_after["full_owner_ids"], validate_swa=False
    )
    window_after = window_route(cache, allocator, tokens, end)
    if window_after["owner_ids"] != owner_ids_before_window:
        raise AssertionError("native split changed Full owners in the effective SWA window")
    mapping_after_window = window_after["mapping"]
    for key in (
        "current_swa_rows_sha256",
        "unique_current_swa_rows",
        "read_map_matches_owner",
    ):
        if mapping_before_window[key] != mapping_after_window[key]:
            raise AssertionError(f"native split changed current SWA mapping field {key}")
    return {
        "boundary": boundary,
        "split_called": True,
        "split_api": "UnifiedRadixCache.touch_prefix -> Rust match_prefix_helper_ -> split_node_",
        "before": {
            "node_ids": signature_before["node_ids"],
            "edge_lengths": signature_before["edge_lengths"],
        },
        "after": {
            "node_ids": signature_after["node_ids"],
            "edge_lengths": signature_after["edge_lengths"],
        },
        "token_path_preserved": True,
        "full_owner_ids_preserved": True,
        "current_mapping": mapping,
        "effective_window_mapping_before": mapping_before_window,
        "effective_window_mapping_after": mapping_after_window,
        "lru_side_effect": {
            "full_before": full_lru_before,
            "full_after": _lru_digest(cache, d.ComponentType.FULL),
            "swa_before": swa_lru_before,
            "swa_after": _lru_digest(cache, d.ComponentType.SWA),
        },
    }


def window_route(cache, allocator, tokens: list[int], end: int) -> dict:
    boundary = max(0, end - WINDOW)
    path = route_to_exact_endpoint(cache, tokens, end)
    if path is None or route_to_exact_endpoint(cache, tokens, boundary) is None:
        raise AssertionError(f"missing endpoint or exact SWA boundary {boundary}:{end}")
    selected = [n for n in path["route"] if n["start"] >= boundary]
    if any(n["end"] > end for n in selected):
        raise AssertionError("SWA boundary splitting left a node extending past endpoint")
    covered = sum(len(n["edge"]) for n in selected)
    expected = end - boundary
    if covered != expected:
        raise AssertionError(f"window path covers {covered} tokens, expected {expected}")
    valid_tokens = sum(len(n["swa_marker"]) for n in selected)
    if valid_tokens != expected:
        raise AssertionError(
            f"SWA data on endpoint window is {valid_tokens}, expected {expected} tokens"
        )
    owners = [owner for n in selected for owner in n["full"]]
    if len(owners) != expected:
        raise AssertionError(f"Full owners on window={len(owners)}, expected {expected}")
    mapping = _verify_owner_mapping(cache, allocator, owners)
    rows = allocator.storage.window_ids(
        allocator.swa_attn_allocator.sub_pool_name,
        torch.tensor(owners, dtype=torch.int64),
    ).to(torch.int64)
    return {
        "node_id": path["node_id"],
        "boundary": boundary,
        "end": end,
        "route": selected,
        "owner_ids": owners,
        "mapping_rows": [int(x) for x in rows.tolist()],
        "mapping": mapping,
    }


class EndpointManager:
    """Content/path-keyed endpoint protection; client IDs never enter policy."""

    def __init__(self, cache, allocator):
        self.cache = cache
        self.allocator = allocator
        self.records: dict[int, dict[str, Any]] = {}
        self.next_record = 1
        self.events: list[dict] = []

    def _matching_endpoint_records(self, item: dict, row: dict) -> list[tuple[int, str]]:
        hit = int(row["joint_prefix_tokens"])
        if hit <= 0 or hit != int(row["full_hit_tokens"]):
            return []
        query = item["prompt"][:hit]
        matched_node = row["match_node"].get("node_id")
        found = []
        for record_id, record in self.records.items():
            for kind in ("P", "D"):
                endpoint = record["endpoints"][kind]
                tokens = endpoint["tokens"]
                if len(tokens) != hit or tokens != query:
                    continue
                path = route_to_exact_endpoint(self.cache, tokens)
                if path is not None and path["node_id"] == matched_node:
                    found.append((record_id, kind))
        return found

    def _lock_endpoint(self, tokens: list[int], kind: str) -> dict:
        end = len(tokens)
        cuts = ensure_window_boundary(self.cache, self.allocator, tokens, end)
        path = route_to_exact_endpoint(self.cache, tokens, end)
        if path is None:
            raise AssertionError(f"cannot resolve {kind} endpoint after native split")
        before_full = {
            int(n["node_id"]): self.cache.tree_core.get_component_device_lock_ref(
                n["node_id"], d.ComponentType.FULL
            )
            for n in path["route"]
        }
        full_lock = self.cache.lock(
            path["node_id"], skip_lock_components=(d.ComponentType.SWA,)
        )
        if full_lock is None:
            raise AssertionError("expected a Full TreeLock receipt")
        swa_lock = None
        try:
            after_full_path = route_to_exact_endpoint(self.cache, tokens, end)
            if after_full_path is None:
                raise AssertionError("Full endpoint disappeared during lock")
            for node in after_full_path["route"]:
                before = before_full.get(node["node_id"], node["full_lock"])
                now = self.cache.tree_core.get_component_device_lock_ref(
                    node["node_id"], d.ComponentType.FULL
                )
                if now != before + 1:
                    raise AssertionError(
                        f"Full lock did not cover path node {node['node_id']}: {before}->{now}"
                    )

            target = window_route(self.cache, self.allocator, tokens, end)
            before_swa = {
                int(n["node_id"]): self.cache.tree_core.get_component_device_lock_ref(
                    n["node_id"], d.ComponentType.SWA
                )
                for n in after_full_path["route"]
            }
            swa_lock = self.cache.lock(
                target["node_id"], skip_lock_components=(d.ComponentType.FULL,)
            )
            if swa_lock is None:
                raise AssertionError("expected an SWA TreeLock receipt")
            target_ids = {n["node_id"] for n in target["route"]}
            checked_path = route_to_exact_endpoint(self.cache, tokens, end)
            if checked_path is None:
                raise AssertionError("SWA endpoint disappeared during lock")
            for node in checked_path["route"]:
                before = before_swa.get(node["node_id"], node["swa_lock"])
                now = self.cache.tree_core.get_component_device_lock_ref(
                    node["node_id"], d.ComponentType.SWA
                )
                expected_delta = 1 if node["node_id"] in target_ids else 0
                if now != before + expected_delta:
                    raise AssertionError(
                        f"SWA receipt coverage mismatch at node {node['node_id']}: "
                        f"{before}->{now}, expected delta {expected_delta}"
                    )
            return {
                "kind": kind,
                "tokens": list(tokens),
                "node_id": checked_path["node_id"],
                "full_path_nodes": [
                    {
                        "node_id": n["node_id"],
                        "start": n["start"],
                        "end": n["end"],
                    }
                    for n in checked_path["route"]
                ],
                "full_lock": full_lock,
                "swa_lock": swa_lock,
                "window": target,
                "cut": cuts,
            }
        except BaseException:
            if swa_lock is not None:
                self.cache.unlock(swa_lock)
            self.cache.unlock(full_lock)
            raise

    def _unlock_endpoint(self, endpoint: dict) -> None:
        self.cache.unlock(endpoint["swa_lock"])
        self.cache.unlock(endpoint["full_lock"])

    def protected_ledger_check(self) -> dict:
        """Compare TreeCore's protected accounting with physically resolved IDs."""
        core = self.cache.tree_core
        full_ids: set[int] = set()
        swa_rows: set[int] = set()
        for record in self.records.values():
            for endpoint in record["protected"]:
                tokens = endpoint["tokens"]
                path = route_to_exact_endpoint(self.cache, tokens)
                if path is None:
                    raise AssertionError("protected endpoint path was evicted")
                full_ids.update(_path_owner_ids(path))
                target = window_route(self.cache, self.allocator, tokens, len(tokens))
                rows = self.allocator.storage.window_ids(
                    self.allocator.swa_attn_allocator.sub_pool_name,
                    torch.tensor(target["owner_ids"], dtype=torch.int64),
                ).tolist()
                swa_rows.update(int(x) for x in rows)
        full_protected = core.component_protected_size(d.ComponentType.FULL)
        swa_protected = core.component_protected_size(d.ComponentType.SWA)
        if full_protected != len(full_ids):
            raise AssertionError(
                f"Full protected ledger {full_protected} != unique owners {len(full_ids)}"
            )
        if swa_protected != len(swa_rows):
            raise AssertionError(
                f"SWA protected ledger {swa_protected} != unique current rows {len(swa_rows)}"
            )
        return {
            "full_protected_tokens": full_protected,
            "full_unique_owner_ids": len(full_ids),
            "swa_protected_tokens": swa_protected,
            "swa_unique_current_rows": len(swa_rows),
        }

    def protected_counts(self) -> dict:
        core = self.cache.tree_core
        return {
            "full": int(core.component_protected_size(d.ComponentType.FULL)),
            "swa": int(core.component_protected_size(d.ComponentType.SWA)),
            "records": len(self.records),
        }

    def after_request(self, item: dict, row: dict, *, compact: bool = False) -> dict:
        matches = self._matching_endpoint_records(item, row)
        if len(matches) == 1:
            previous_id, endpoint_kind = matches[0]
            selected = [endpoint_kind]
            decision = "exact-previous-" + endpoint_kind
        else:
            previous_id = None
            selected = ["P", "D"]
            decision = "conservative-dual" if not matches else "ambiguous-dual"

        prompt = list(item["prompt"])
        finished = prompt + list(item["output"][:-1])
        candidates = {"P": prompt, "D": finished}
        if compact:
            before_handoff = self.protected_counts()
        elif self.records:
            before_handoff = self.protected_ledger_check()
        else:
            before_handoff = {
                "full_protected_tokens": 0,
                "full_unique_owner_ids": 0,
                "swa_protected_tokens": 0,
                "swa_unique_current_rows": 0,
            }
        new_protection = []
        try:
            for kind in selected:
                new_protection.append(self._lock_endpoint(candidates[kind], kind))
        except BaseException:
            for endpoint in reversed(new_protection):
                self._unlock_endpoint(endpoint)
            raise
        handoff_peak = {
            "full_protected_tokens": self.cache.tree_core.component_protected_size(
                d.ComponentType.FULL
            ),
            "swa_protected_tokens": self.cache.tree_core.component_protected_size(
                d.ComponentType.SWA
            ),
        }

        old = self.records.get(previous_id) if previous_id is not None else None
        record_id = previous_id if old is not None else self.next_record
        if old is None:
            self.next_record += 1
        # The new lock set is live before any old receipt is released.
        self.records[record_id] = {
            "endpoints": {
                k: {"tokens": candidates[k], "node_id": new_protection[0]["node_id"] if k == selected[0] else None}
                for k in ("P", "D")
            },
            "protected": new_protection,
        }
        if old is not None:
            for endpoint in old["protected"]:
                self._unlock_endpoint(endpoint)

        after_handoff = (
            self.protected_counts() if compact else self.protected_ledger_check()
        )
        event = {
            "send_position": item["send_position"],
            "round": item["round"],
            "decision": decision,
            "record_id": record_id,
            "matched_endpoint_records": matches,
            "match_full_tokens": row["full_hit_tokens"],
            "match_joint_tokens": row["joint_prefix_tokens"],
            "oracle_tokens_offline_only": row["oracle_tokens"],
            "selected_endpoints": selected,
            "previous_record_replaced": previous_id,
            "protected_before_handoff": before_handoff,
            "protected_peak_after_new_acquire_before_old_release": handoff_peak,
            "protected_after_handoff": after_handoff,
            "treecore_protected": after_handoff,
            "selected_windows": [
                {
                    "kind": e["kind"],
                    "start": e["window"]["boundary"],
                    "end": e["window"]["end"],
                    "unique_current_swa_rows": e["window"]["mapping"]["unique_current_swa_rows"],
                    "split_called": e["cut"]["split_called"],
                    **({"cut": e["cut"]} if not compact else {}),
                }
                for e in new_protection
            ],
            "active_records": len(self.records),
            "allocator_byte_accounting_errors": self.allocator.verify_byte_accounting(),
        }
        self.events.append(event)
        if event["allocator_byte_accounting_errors"]:
            raise AssertionError(event["allocator_byte_accounting_errors"])
        return event

    def release_record(self, record_id: int) -> None:
        record = self.records.pop(record_id)
        for endpoint in record["protected"]:
            self._unlock_endpoint(endpoint)

    def cleanup(self) -> dict:
        for record_id in list(self.records):
            self.release_record(record_id)
        core = self.cache.tree_core
        result = {
            "remaining_records": len(self.records),
            "full_protected_after_cleanup": core.component_protected_size(
                d.ComponentType.FULL
            ),
            "swa_protected_after_cleanup": core.component_protected_size(
                d.ComponentType.SWA
            ),
            "allocator_byte_accounting_errors": self.allocator.verify_byte_accounting(),
        }
        if any(result[k] for k in (
            "remaining_records",
            "full_protected_after_cleanup",
            "swa_protected_after_cleanup",
            "allocator_byte_accounting_errors",
        )):
            raise AssertionError(f"endpoint lock cleanup leaked ownership: {result}")
        return result


def _prepared_fixture(condition: str):
    raw, order = d.build_fixture()
    if len(raw) != 800 or len(order) != 800:
        raise AssertionError(f"fixture cardinality is {len(raw)}/{len(order)}, expected 800")
    fixture = d.prepare_history_fixture(
        raw,
        continuous_history=condition == "F",
        checkpoint_on_finish=True,
    )
    del raw
    return fixture, order


def _trim_python_heap() -> None:
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (AttributeError, OSError):
        pass


def _rss_kib() -> int:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except OSError:
        pass
    return -1


def _guard_cpu_arena_zeroing(events: list[dict], max_bytes: int = 1024**3):
    """Observe real CPU backing zero calls and stop before an arena-wide touch."""
    from sglang.srt.mem_cache.kv.memory import arena as arena_module

    original_zero = arena_module.zero_pages
    original_bind_zero = arena_module.bind_zero_pages

    def check(kind: str, pages: torch.Tensor, page_bytes: int) -> None:
        units = int(pages.numel())
        zero_bytes = units * int(page_bytes)
        event = next((item for item in events if item["kind"] == kind), None)
        if event is None:
            event = {
                "kind": kind,
                "calls": 0,
                "physical_units_total": 0,
                "zero_bytes_total": 0,
                "max_single_zero_bytes": 0,
                "max_rss_kib_before": 0,
            }
            events.append(event)
        event["calls"] += 1
        event["physical_units_total"] += units
        event["zero_bytes_total"] += zero_bytes
        event["max_single_zero_bytes"] = max(event["max_single_zero_bytes"], zero_bytes)
        rss = _rss_kib()
        event["max_rss_kib_before"] = max(event["max_rss_kib_before"], rss)
        if event["calls"] == 1 or zero_bytes > max_bytes:
            print(json.dumps({"stage": "cpu_arena_zero", **event}), flush=True)
        if zero_bytes > max_bytes:
            raise RuntimeError(
                "T007-J CPU diagnostic guard stopped arena zero request above "
                f"{max_bytes} bytes: kind={kind} units={units} bytes={zero_bytes}"
            )

    def traced_zero(raw, pages, num_pages, page_bytes):
        check("zero_pages", pages, page_bytes)
        return original_zero(raw, pages, num_pages, page_bytes)

    def traced_bind_zero(
        raw,
        virtual_units,
        v2p,
        p2v,
        *,
        num_pages,
        page_bytes,
        start_page=None,
        pages=None,
    ):
        check("bind_zero_pages", virtual_units, page_bytes)
        return original_bind_zero(
            raw,
            virtual_units,
            v2p,
            p2v,
            num_pages=num_pages,
            page_bytes=page_bytes,
            start_page=start_page,
            pages=pages,
        )

    arena_module.zero_pages = traced_zero
    arena_module.bind_zero_pages = traced_bind_zero

    def restore():
        arena_module.zero_pages = original_zero
        arena_module.bind_zero_pages = original_bind_zero

    return restore


def _run_one(cache, allocator, item, evictions):
    return i.run_request_interval128(
        cache,
        allocator,
        item,
        evictions,
        checkpoint_on_finish=True,
    )


def _pool_residency(allocator) -> dict:
    bands = {
        band.sub_pool_name: {
            "allocated_units": int(band.allocated_count()),
            "entry_bytes": int(band.entry_bytes),
            "live_bytes": int(band.allocated_count()) * int(band.entry_bytes),
        }
        for band in allocator.members
    }
    return {"bands": bands, "resident_kv_bytes": sum(x["live_bytes"] for x in bands.values())}


def attach_unified_capacity_accounting(
    cache, allocator, events: list[dict], *, sink_bytes: int | None = None
) -> None:
    """Observe the real shared arena decision without per-pool shortfall guesses."""
    core = cache.tree_core
    originals = {
        "evict_for_alloc": cache.evict_for_alloc,
        "evict": cache.evict,
    }
    window_names = tuple(allocator.window_pool_names())
    if sink_bytes is None:
        sink_bytes = max(int(band.entry_bytes_per_page) for band in allocator.members)
    sink_bytes = int(sink_bytes)

    def record(path, demand, reclaim, *args, **kwargs):
        before = _pool_residency(allocator)
        compaction_before = bool(allocator.compaction_can_run())
        full_tokens = int(demand.full_tokens if path == "evict_for_alloc" else demand.num_tokens)
        window_tokens = dict(
            demand.window_tokens if path == "evict_for_alloc" else demand.window_num_tokens
        )
        unknown = set(window_tokens) - set(window_names)
        if unknown:
            raise AssertionError(f"demand has unknown window pools {sorted(unknown)}; expected {window_names}")
        for name in window_names:
            window_tokens.setdefault(name, 0)
        page_size = allocator.page_size
        members = {band.sub_pool_name: band for band in allocator.members}
        demand_bytes = (
            ((full_tokens + page_size - 1) // page_size)
            * members[allocator.full_attn_allocator.sub_pool_name].entry_bytes_per_page
            + sum(
                ((tokens + page_size - 1) // page_size)
                * members[name].entry_bytes_per_page
                for name, tokens in window_tokens.items()
            )
        )
        fits_before = allocator.ensure_capacity(
            demand if path == "evict_for_alloc" else KVDemand(full_tokens, window_tokens).checked(window_names)
        )
        protected_before = {
            "full": int(core.component_protected_size(d.ComponentType.FULL)),
            "swa": int(core.component_protected_size(d.ComponentType.SWA)),
            "full_evictable": int(core.component_evictable_size(d.ComponentType.FULL)),
            "swa_evictable": int(core.component_evictable_size(d.ComponentType.SWA)),
        }
        result = reclaim(demand, *args, **kwargs)
        after = _pool_residency(allocator)
        fits_after = allocator.ensure_capacity(
            demand if path == "evict_for_alloc" else KVDemand(full_tokens, window_tokens).checked(window_names)
        )
        bands = set(before["bands"]) | set(after["bands"])
        delta_bytes = {
            name: before["bands"].get(name, {}).get("live_bytes", 0)
            - after["bands"].get(name, {}).get("live_bytes", 0)
            for name in bands
        }
        protected_after = {
            "full": int(core.component_protected_size(d.ComponentType.FULL)),
            "swa": int(core.component_protected_size(d.ComponentType.SWA)),
            "full_evictable": int(core.component_evictable_size(d.ComponentType.FULL)),
            "swa_evictable": int(core.component_evictable_size(d.ComponentType.SWA)),
        }
        full_reclaimed = int(getattr(result, "num_tokens_evicted", 0))
        window_reclaimed = dict(getattr(result, "window_num_tokens_evicted", {}))
        if after["resident_kv_bytes"] + sink_bytes > allocator.arena.total_bytes:
            raise AssertionError("native KV bytes plus padding sink exceeded shared arena")
        events.append({
            "path": path,
            "demand": {"full_tokens": full_tokens, "window_tokens": window_tokens},
            "joint_demand_bytes": demand_bytes,
            "joint_available_bytes_before": max(
                0, allocator.arena.total_bytes - sink_bytes - before["resident_kv_bytes"]
            ),
            "sink_bytes": sink_bytes,
            "direct_allocatable_bytes_before": max(
                0, allocator.arena.total_bytes - sink_bytes - before["resident_kv_bytes"]
            ),
            "fits_before": bool(fits_before),
            "resident_before": before,
            "protected_before": protected_before,
            "full_reclaimed_tokens": full_reclaimed,
            "window_reclaimed_tokens": window_reclaimed,
            "reclaimed_bytes_by_pool": delta_bytes,
            "resident_after": after,
            "protected_after": protected_after,
            "joint_available_bytes_after": max(
                0, allocator.arena.total_bytes - sink_bytes - after["resident_kv_bytes"]
            ),
            "direct_allocatable_bytes_after": max(
                0, allocator.arena.total_bytes - sink_bytes - after["resident_kv_bytes"]
            ),
            "fits_after": bool(fits_after),
            "ordinary_component_fallback": bool(
                cache.evicts_by_joint_lru
                and not compaction_before
                and not fits_before
            ),
        })
        return result

    cache.evict_for_alloc = lambda demand: record(
        "evict_for_alloc", demand, originals["evict_for_alloc"]
    )
    cache.evict = lambda params: record("evict", params, originals["evict"])


def compact_capacity_events(events: list[dict], item: dict) -> dict:
    """Keep allocation pressure and real reclaim evidence per request only."""
    if not events:
        return {
            "send_position": item["send_position"],
            "client": item["client"],
            "round": item["round"],
            "allocation_calls": 0,
            "total_full_reclaimed": 0,
            "total_swa_reclaimed": 0,
            "max_joint_shortfall_bytes": 0,
            "any_joint_capacity_pressure": False,
            "joint_capacity_reclaims": 0,
            "reclaim_events": [],
        }
    reclaim_events = []
    total_full_reclaimed = 0
    total_swa_reclaimed = 0
    max_joint_shortfall_bytes = 0
    max_full_shortfall = 0
    max_swa_shortfall = 0
    path_counts: dict[str, int] = {}
    for event in events:
        path = event.get("path", "unknown")
        path_counts[path] = path_counts.get(path, 0) + 1
        if "full_reclaimed_tokens" in event:
            full_reclaimed = int(event["full_reclaimed_tokens"])
            window_reclaimed = sum(int(x) for x in event["window_reclaimed_tokens"].values())
            total_full_reclaimed += full_reclaimed
            total_swa_reclaimed += window_reclaimed
            fits_before = bool(event["fits_before"])
            joint_demand_bytes = int(event["joint_demand_bytes"])
            available_before = int(event["joint_available_bytes_before"])
            shortfall_bytes = max(0, joint_demand_bytes - available_before)
            max_joint_shortfall_bytes = max(
                max_joint_shortfall_bytes, 0 if fits_before else shortfall_bytes
            )
            if not fits_before or full_reclaimed or window_reclaimed:
                reclaim_events.append({
                    "path": path,
                    "joint_demand_bytes": joint_demand_bytes,
                    "joint_available_bytes_before": available_before,
                    "joint_shortfall_bytes": shortfall_bytes,
                    "fits_before": fits_before,
                    "fits_after": bool(event["fits_after"]),
                    "resident_before_bytes": event["resident_before"]["resident_kv_bytes"],
                    "resident_after_bytes": event["resident_after"]["resident_kv_bytes"],
                    "protected_before": event["protected_before"],
                    "protected_after": event["protected_after"],
                    "full_reclaimed_tokens": full_reclaimed,
                    "window_reclaimed_tokens": event["window_reclaimed_tokens"],
                    "reclaimed_bytes_by_pool": event["reclaimed_bytes_by_pool"],
                    "ordinary_component_fallback": event["ordinary_component_fallback"],
                })
            continue
        total_full_reclaimed += int(event.get("full_evicted", 0))
        window_reclaimed = sum(int(x) for x in event.get("window_evicted", {}).values())
        total_swa_reclaimed += window_reclaimed
        max_full_shortfall = max(max_full_shortfall, int(event.get("full_shortfall", 0)))
        max_swa_shortfall = max(max_swa_shortfall, int(event.get("swa_shortfall", 0)))
        if int(event.get("full_evicted", 0)) or window_reclaimed:
            reclaim_events.append({
                "path": path,
                "full_available_before": event.get("full_available_before"),
                "swa_available_before": event.get("swa_available_before"),
                "full_demand": event.get("full_demand"),
                "window_demand": event.get("window_demand"),
                "full_shortfall": event.get("full_shortfall"),
                "swa_shortfall": event.get("swa_shortfall"),
                "full_reclaimed": event.get("full_evicted", 0),
                "swa_reclaimed": event.get("window_evicted", {}),
            })
    return {
        "send_position": item["send_position"],
        "client": item["client"],
        "round": item["round"],
        "allocation_calls": len(events),
        "path_counts": path_counts,
        "total_full_reclaimed": total_full_reclaimed,
        "total_swa_reclaimed": total_swa_reclaimed,
        "max_full_shortfall": max_full_shortfall,
        "max_swa_shortfall": max_swa_shortfall,
        "max_joint_shortfall_bytes": max_joint_shortfall_bytes,
        "any_joint_capacity_pressure": any(not e.get("fits_before", True) for e in events),
        "joint_capacity_reclaims": sum(
            1 for e in events if not e.get("fits_before", True) and e.get("fits_after", False)
        ),
        "reclaim_events": reclaim_events,
    }


def describe_protected_victim(
    manager: EndpointManager, node_id: int, records: dict | None = None
) -> list[dict]:
    """Map an observed victim to previously protected Full/window intervals."""
    matches = []
    for record_id, record in (manager.records if records is None else records).items():
        for endpoint in record["protected"]:
            full_nodes = endpoint["full_path_nodes"]
            full_span = next(
                (
                    {"start": n["start"], "end": n["end"]}
                    for n in full_nodes
                    if int(n["node_id"]) == int(node_id)
                ),
                None,
            )
            window_span = next(
                (
                    {"start": n["start"], "end": n["end"]}
                    for n in endpoint["window"]["route"]
                    if int(n["node_id"]) == int(node_id)
                ),
                None,
            )
            if full_span is not None or window_span is not None:
                matches.append(
                    {
                        "record_id": record_id,
                        "endpoint_kind": endpoint["kind"],
                        "full_path_span": full_span,
                        "protected_swa_window": window_span,
                        "swa_interval": [
                            endpoint["window"]["boundary"],
                            endpoint["window"]["end"],
                        ],
                    }
                )
    return matches


def attach_joint_victim_capture(
    cache, state: dict, events: list[dict], *, detailed: bool = True
) -> None:
    """Record the Rust-selected joint victim and its actual component delta."""
    core = cache.tree_core
    original_pick = core.next_joint_eviction_victim
    original_step = cache._evict_device_next_node
    original_leaf = cache._evict_device_leaf
    original_walk = cache._evict_by_joint_lru
    active = {"walk": False, "selected": None}

    def component_name(component):
        return "full" if int(component) == int(d.ComponentType.FULL) else "swa"

    def pick():
        result = original_pick()
        if result is None:
            active["selected"] = None
            return None
        component, node_id = result
        full_value = core.get_component_device_value(node_id, d.ComponentType.FULL)
        swa_value = core.get_component_device_value(node_id, d.ComponentType.SWA)
        record = {
            "send_position": state["item"]["send_position"],
            "component": component_name(component),
            "node_id": int(node_id),
            "selected_by": "Rust next_joint_eviction_victim",
            "edge_tokens": len(core.get_node_token_ids(node_id)),
            "full_tokens_before": 0 if full_value is None else int(full_value.numel()),
            "swa_tokens_before": 0 if swa_value is None else int(swa_value.numel()),
            "full_lock": int(core.get_component_device_lock_ref(node_id, d.ComponentType.FULL)),
            "swa_lock": int(core.get_component_device_lock_ref(node_id, d.ComponentType.SWA)),
        }
        if detailed:
            record["before"] = i._node_digest(core, node_id)
        events.append(record)
        active["selected"] = record
        return result

    def step(component, tracker):
        selected = active["selected"]
        before = None
        if selected is not None and selected["component"] == component_name(component):
            if detailed:
                before = i._node_digest(core, selected["node_id"])
            else:
                before = int(tracker.get(component, 0))
        tracker_before = {str(k): int(v) for k, v in tracker.items()}
        result = original_step(component, tracker)
        if selected is not None and selected["component"] == component_name(component):
            after = i._node_digest(core, selected["node_id"]) if detailed and core.contains_node(selected["node_id"]) else None
            delta = {
                str(k): int(v) - tracker_before.get(str(k), 0)
                for k, v in tracker.items()
            }
            selected["execution"] = {
                "after": after,
                "tracker_delta": delta,
                "returned_node_id": None if result[0] is None else int(result[0]),
                "made_progress": bool(result[1]),
            }
        return result

    def leaf(node_id, tracker):
        selected = active["selected"]
        matches = (
            selected is not None
            and selected["component"] == "full"
            and selected["node_id"] == int(node_id)
        )
        before = i._node_digest(core, node_id) if matches and detailed else ({} if matches else None)
        tracker_before = {str(k): int(v) for k, v in tracker.items()}
        result = original_leaf(node_id, tracker)
        if before is not None:
            after = i._node_digest(core, node_id) if detailed and core.contains_node(node_id) else None
            execution = {
                "before": before,
                "after": after,
                "tracker_delta": {
                    str(k): int(v) - tracker_before.get(str(k), 0)
                    for k, v in tracker.items()
                },
                "backup_kv_returned": result is not None,
            }
            if detailed:
                execution["changed_components"] = [
                    name
                    for name in ("full", "swa")
                    if before.get(f"{name}_value_sha256")
                    != after.get(f"{name}_value_sha256")
                ]
            selected["execution"] = execution
        return result

    def walk(params, tracker, **kwargs):
        active["walk"] = True
        try:
            return original_walk(params, tracker, **kwargs)
        finally:
            active["walk"] = False
            active["selected"] = None

    core.next_joint_eviction_victim = pick
    cache._evict_device_next_node = step
    cache._evict_device_leaf = leaf
    cache._evict_by_joint_lru = walk


def _mechanism_cell(condition: str, rows: list[dict], out_dir: Path) -> dict:
    cache, allocator, runtime = build_native_cache()
    print(json.dumps({"stage": "native_cache_ready", "condition": condition, "rss_kib": _rss_kib()}), flush=True)
    zero_events: list[dict] = []
    restore_zero_guard = _guard_cpu_arena_zeroing(zero_events)
    manager = EndpointManager(cache, allocator)
    evictions: list[dict] = []
    accounting_context = {"item": rows[0], "prior_items": []}
    d._attach_accounting(cache, allocator, evictions, accounting_context)
    victim_events = []
    capture_state = {"item": rows[0]}
    attach_joint_victim_capture(cache, capture_state, victim_events)
    chosen_client = rows[0]["client"]  # only selects a fixture chain for offline mechanism coverage
    chain = [r for r in rows if r["client"] == chosen_client][:3]
    observed = []
    coarse_finished_lock_probe = None
    for index, item in enumerate(chain):
        accounting_context["item"] = item
        accounting_context["prior_items"] = chain[:index]
        capture_state["item"] = item
        print(json.dumps({"stage": "before_request", "send_position": item["send_position"], "rss_kib": _rss_kib()}), flush=True)
        reclaim_start = len(evictions)
        row = _run_one(cache, allocator, item, evictions)
        capacity_summary = compact_capacity_events(evictions[reclaim_start:], item)
        del evictions[reclaim_start:]
        evictions.append(capacity_summary)
        print(json.dumps({"stage": "after_request", "send_position": item["send_position"], "rss_kib": _rss_kib()}), flush=True)
        if row["prefix_len_after_req_init"] != row["joint_prefix_tokens"]:
            raise AssertionError("Req prefix did not use the production joint match")
        if condition == "F" and index == 0:
            finished = list(item["prompt"]) + list(item["output"][:-1])
            coarse_path = route_to_exact_endpoint(cache, finished)
            if coarse_path is None:
                raise AssertionError("cannot resolve F finished endpoint before window split")
            core = cache.tree_core
            before = core.component_protected_size(d.ComponentType.SWA)
            receipt = cache.lock(
                coarse_path["node_id"],
                skip_lock_components=(d.ComponentType.FULL,),
            )
            if receipt is None:
                raise AssertionError("native coarse F SWA lock returned no receipt")
            try:
                after = core.component_protected_size(d.ComponentType.SWA)
                coarse_finished_lock_probe = {
                    "description": "native SWA lock before experimental endpoint boundary split",
                    "endpoint_tokens": len(finished),
                    "sliding_window": WINDOW,
                    "actual_protected_delta": after - before,
                    "path_nodes": [
                        {
                            "node_id": n["node_id"],
                            "start": n["start"],
                            "end": n["end"],
                            "key_tokens": n["end"] - n["start"],
                            "swa_value_tokens": len(n["swa_marker"]),
                        }
                        for n in coarse_path["route"]
                    ],
                    "receipt_anchor_node_id": coarse_path["node_id"],
                }
            finally:
                cache.unlock(receipt)
            restored = core.component_protected_size(d.ComponentType.SWA)
            coarse_finished_lock_probe["protected_after_receipt_release"] = restored
            if restored != before:
                raise AssertionError("coarse F SWA lock receipt did not restore its baseline")
            if coarse_finished_lock_probe["actual_protected_delta"] != 1278:
                raise AssertionError(
                    "expected native F coarse lock to cover 255+1023 SWA tokens, got "
                    f"{coarse_finished_lock_probe['actual_protected_delta']}"
                )
        event = manager.after_request(item, row)
        observed.append({
            "send_position": item["send_position"],
            "round": item["round"],
            "prompt_sha": item["prompt_sha"],
            "oracle_tokens": row["oracle_tokens"],
            "full_hit_tokens": row["full_hit_tokens"],
            "joint_hit_tokens": row["joint_prefix_tokens"],
            "finish_node_id": row["finish_node_id"],
            "prompt_node_id": row["prompt_node_id"],
            "oracle_exact": (
                row["full_hit_tokens"] == row["oracle_tokens"]
                and row["joint_prefix_tokens"] == row["oracle_tokens"]
            ),
            "endpoint_decision": event,
        })
    restore_zero_guard()
    first = observed[0]["endpoint_decision"]
    if first["selected_endpoints"] != ["P", "D"]:
        raise AssertionError("cold start did not protect both endpoints")
    unique_initial_swa = first["treecore_protected"]["swa_protected_tokens"]
    # P=1024 and D=1279; the exact two 1,023-token windows overlap in 768 slots.
    expected_initial_union = min(1024, WINDOW) + min(1279, WINDOW) - max(
        0, WINDOW - (1279 - 1024)
    )
    if unique_initial_swa != expected_initial_union:
        raise AssertionError(
            f"initial dual endpoint protected {unique_initial_swa} SWA slots; "
            f"logical interval union expects {expected_initial_union}"
        )
    if len(observed) > 1:
        expected_kind = "P" if condition == "E" else "D"
        if observed[1]["endpoint_decision"]["decision"] != f"exact-previous-{expected_kind}":
            raise AssertionError(
                f"{condition} continuation selected "
                f"{observed[1]['endpoint_decision']['decision']}, expected {expected_kind}"
            )
        target_endpoint = observed[1]["endpoint_decision"]["selected_windows"]
        if len(target_endpoint) != 1 or target_endpoint[0]["end"] - target_endpoint[0]["start"] != WINDOW:
            raise AssertionError("steady endpoint protection was not exactly one SWA window")
    cleanup = manager.cleanup()
    mapping = i._actual_swa_mapping_audit(cache, allocator)
    if not mapping["all_pairable_live_tree_refs_have_current_owner_mapping"]:
        raise AssertionError("endpoint mechanism left an invalid owner read mapping")
    if allocator.verify_byte_accounting():
        raise AssertionError(allocator.verify_byte_accounting())
    return {
        "condition": condition,
        "runtime": runtime,
        "fixture_chain_client_for_offline_selection": chosen_client,
        "requests": observed,
        "initial_dual_endpoint_swa_union": unique_initial_swa,
        "initial_dual_endpoint_expected_union": expected_initial_union,
        "coarse_finished_lock_probe": coarse_finished_lock_probe,
        "cleanup": cleanup,
        "final_mapping_audit": mapping,
        "capacity_events": evictions,
        "native_joint_victims": victim_events,
        "cpu_arena_zero_calls": zero_events,
    }


def _shared_prefix_and_switch_case(condition: str, first_item: dict) -> dict:
    """A partial continuation must fall back safely without stealing shared locks."""
    cache, allocator, runtime = build_native_cache()
    manager = EndpointManager(cache, allocator)
    evictions: list[dict] = []
    accounting_context = {"item": first_item, "prior_items": []}
    d._attach_accounting(cache, allocator, evictions, accounting_context)
    capture_state = {"item": first_item}
    victim_events = []
    attach_joint_victim_capture(cache, capture_state, victim_events)

    reclaim_start = len(evictions)
    first_row = _run_one(cache, allocator, first_item, evictions)
    evictions[:] = [compact_capacity_events(evictions[reclaim_start:], first_item)]
    first_event = manager.after_request(first_item, first_row)
    first_record = first_event["record_id"]
    common_len = 512
    suffix = [2_000_000_000 + n for n in range(len(first_item["prompt"]) - common_len)]
    second_prompt = list(first_item["prompt"][:common_len]) + suffix
    second = dict(first_item)
    second["prompt"] = second_prompt
    second["prompt_sha"] = d._token_hash(second_prompt)
    second["output"] = list(first_item["output"])
    second["round"] = int(first_item["round"]) + 1
    accounting_context["item"] = second
    accounting_context["prior_items"] = [first_item]
    capture_state["item"] = second
    reclaim_start = len(evictions)
    second_row = _run_one(cache, allocator, second, evictions)
    evictions[:] = [
        evictions[0],
        compact_capacity_events(evictions[reclaim_start:], second),
    ]
    if second_row["full_hit_tokens"] != common_len or second_row["joint_prefix_tokens"] != common_len:
        raise AssertionError(
            "partial mode-switch fixture did not produce the intended exact shared prefix: "
            f"Full={second_row['full_hit_tokens']} joint={second_row['joint_prefix_tokens']}"
        )
    second_event = manager.after_request(second, second_row)
    if second_event["decision"] != "conservative-dual":
        raise AssertionError("partial match did not trigger the conservative dual-endpoint fallback")
    second_record = second_event["record_id"]
    if second_record == first_record:
        raise AssertionError("partial match incorrectly associated with the first endpoint record")

    common_path = route_to_exact_endpoint(cache, second_prompt, common_len)
    if common_path is None:
        raise AssertionError("shared-prefix endpoint disappeared after the second request")
    before_release = [
        {
            "node_id": n["node_id"],
            "start": n["start"],
            "end": n["end"],
            "full_lock": cache.tree_core.get_component_device_lock_ref(
                n["node_id"], d.ComponentType.FULL
            ),
            "swa_lock": cache.tree_core.get_component_device_lock_ref(
                n["node_id"], d.ComponentType.SWA
            ),
        }
        for n in common_path["route"]
    ]
    manager.release_record(second_record)
    after_release_path = route_to_exact_endpoint(cache, second_prompt, common_len)
    after_release = [
        {
            "node_id": n["node_id"],
            "start": n["start"],
            "end": n["end"],
            "full_lock": cache.tree_core.get_component_device_lock_ref(
                n["node_id"], d.ComponentType.FULL
            ),
            "swa_lock": cache.tree_core.get_component_device_lock_ref(
                n["node_id"], d.ComponentType.SWA
            ),
        }
        for n in after_release_path["route"]
    ]
    if not after_release or any(n["full_lock"] <= 0 for n in after_release):
        raise AssertionError("releasing the second record removed another path's Full protection")
    if any(n["start"] >= 1 and n["swa_lock"] <= 0 for n in after_release):
        raise AssertionError("releasing the second record removed shared SWA window protection")
    shared_ledger = manager.protected_ledger_check()
    cleanup = manager.cleanup()
    mapping = i._actual_swa_mapping_audit(cache, allocator)
    return {
        "condition": condition,
        "synthetic_mode_switch": "512-token shared prefix followed by a divergent suffix",
        "first_request_decision": first_event["decision"],
        "second_match": {
            "full": second_row["full_hit_tokens"],
            "joint": second_row["joint_prefix_tokens"],
            "decision": second_event["decision"],
        },
        "shared_path_before_release": before_release,
        "shared_path_after_second_record_release": after_release,
        "other_receipt_remained_effective": True,
        "remaining_record_ledger": shared_ledger,
        "cleanup": cleanup,
        "mapping_audit": mapping,
        "runtime": runtime,
        "native_joint_victims": victim_events,
    }


def _short_cell(
    condition: str,
    rows: list[dict],
    expected_order: list[dict],
    out_dir: Path,
    *,
    limit: int = LIMIT,
    full_run: bool = False,
) -> dict:
    if len(rows) != limit or len(expected_order) != FULL_LIMIT:
        raise AssertionError(
            f"fixture cardinality mismatch: rows={len(rows)} limit={limit} order={len(expected_order)}"
        )
    cache, allocator, runtime = build_native_cache()
    manager = EndpointManager(cache, allocator)
    evictions: list[dict] = []
    accounting_context = {"item": rows[0], "prior_items": []}
    if full_run:
        attach_unified_capacity_accounting(cache, allocator, evictions)
    else:
        d._attach_accounting(cache, allocator, evictions, accounting_context)
    victim_events = []
    capture_state = {"item": rows[0]}
    attach_joint_victim_capture(cache, capture_state, victim_events, detailed=not full_run)
    results = []
    first_failure = None
    round_summaries = []
    for index, item in enumerate(rows[:limit]):
        accounting_context["item"] = item
        accounting_context["prior_items"] = rows[:index]
        capture_state["item"] = item
        reclaim_start = len(evictions)
        victim_start = len(victim_events)
        prior_records = manager.records.copy()
        expected = expected_order[item["send_position"]]
        if (
            int(expected["client"]) != item["client"]
            or int(expected["len"]) != len(item["prompt"])
            or expected["sha"] != item["prompt_sha"]
        ):
            raise AssertionError(f"frozen M06 identity mismatch at send {item['send_position']}")
        capture_state["item"] = item
        row = _run_one(cache, allocator, item, evictions)
        if not row["lock_returned_after_release"] or row["decode_owned_tokens_after_release"] != 0:
            raise AssertionError(f"request ownership not returned at send {item['send_position']}")
        capacity_summary = compact_capacity_events(evictions[reclaim_start:], item)
        del evictions[reclaim_start:]
        evictions.append(capacity_summary)
        request_victims = victim_events[victim_start:]
        if not full_run:
            for victim in request_victims:
                victim["prior_protected_endpoint_membership"] = describe_protected_victim(
                    manager, victim["node_id"]
                )
        event = manager.after_request(item, row, compact=full_run)
        residency = _pool_residency(allocator)
        if residency["resident_kv_bytes"] > allocator.arena.total_bytes:
            raise AssertionError(f"arena budget exceeded at send {item['send_position']}")
        result = {
            "send_position": item["send_position"],
            "client": item["client"],
            "round": item["round"],
            "prompt_len": len(item["prompt"]),
            "prompt_sha": item["prompt_sha"],
            "oracle_tokens": row["oracle_tokens"],
            "full_hit_tokens": row["full_hit_tokens"],
            "joint_hit_tokens": row["joint_prefix_tokens"],
            "joint_over_input": row["joint_prefix_tokens"] / len(item["prompt"]),
            "joint_over_oracle": (
                row["joint_prefix_tokens"] / row["oracle_tokens"]
                if row["oracle_tokens"]
                else 1.0
            ),
            "prompt_node_id": row["prompt_node_id"],
            "finish_node_id": row["finish_node_id"],
            "endpoint_decision": event,
            "request_peak_kv_bytes": row["request_peak_kv_bytes"],
            "resident_kv_bytes_after_release": residency["resident_kv_bytes"],
            "resident_pools_after_release": residency["bands"],
            "request_reclaims": [capacity_summary],
            "native_joint_victims": request_victims if not full_run else [
                {k: v for k, v in victim.items() if k in (
                    "send_position", "component", "node_id", "selected_by",
                    "edge_tokens", "full_tokens_before", "swa_tokens_before",
                    "full_lock", "swa_lock", "execution", "prior_protected_endpoint_membership",
                )}
                for victim in request_victims
            ],
        }
        results.append(result)
        round_boundary = (item["send_position"] + 1) % CLIENTS == 0
        if round_boundary:
            ledger = manager.protected_ledger_check()
            this_round = [x for x in results if x["round"] == item["round"]]
            round_victims = [v for v in victim_events if v["send_position"] in {
                x["send_position"] for x in this_round
            }]
            round_reclaims = [x["request_reclaims"][0] for x in this_round]
            decisions = {}
            for x in this_round:
                name = x["endpoint_decision"]["decision"]
                decisions[name] = decisions.get(name, 0) + 1
            round_summaries.append({
                "round": item["round"],
                "requests": len(this_round),
                "oracle_tokens": sum(x["oracle_tokens"] for x in this_round),
                "full_hit_tokens": sum(x["full_hit_tokens"] for x in this_round),
                "joint_hit_tokens": sum(x["joint_hit_tokens"] for x in this_round),
                "fully_reused_requests": sum(
                    x["oracle_tokens"] == x["full_hit_tokens"] == x["joint_hit_tokens"]
                    for x in this_round
                ),
                "endpoint_decisions": decisions,
                "active_endpoint_records": manager.protected_counts()["records"],
                "protected_ledger": ledger,
                "resident_full_swa_bytes": residency["resident_kv_bytes"],
                "resident_pools": residency["bands"],
                "resident_kv_peak_bytes": max(x["resident_kv_bytes_after_release"] for x in this_round),
                "request_peak_kv_bytes": max(x["request_peak_kv_bytes"] for x in this_round),
                "handoff_full_peak": max(
                    x["endpoint_decision"]["protected_peak_after_new_acquire_before_old_release"]["full_protected_tokens"]
                    for x in this_round
                ),
                "handoff_swa_peak": max(
                    x["endpoint_decision"]["protected_peak_after_new_acquire_before_old_release"]["swa_protected_tokens"]
                    for x in this_round
                ),
                "full_reclaimed_tokens": sum(x["total_full_reclaimed"] for x in round_reclaims),
                "swa_reclaimed_tokens": sum(x["total_swa_reclaimed"] for x in round_reclaims),
                "joint_capacity_reclaims": sum(x.get("joint_capacity_reclaims", 0) for x in round_reclaims),
                "joint_victim_count": len(round_victims),
                "ordinary_component_fallback_count": sum(
                    1 for x in round_reclaims for e in x["reclaim_events"]
                    if e.get("ordinary_component_fallback")
                ),
                "allocator_byte_accounting_errors": allocator.verify_byte_accounting(),
            })
            if round_summaries[-1]["allocator_byte_accounting_errors"]:
                raise AssertionError(f"allocator accounting failed at round {item['round']}")
        if (
            row["full_hit_tokens"] != row["oracle_tokens"]
            or row["joint_prefix_tokens"] != row["oracle_tokens"]
        ):
            first_failure = {
                "send_position": item["send_position"],
                "client": item["client"],
                "round": item["round"],
                "oracle": row["oracle_tokens"],
                "full": row["full_hit_tokens"],
                "joint": row["joint_prefix_tokens"],
                "decision": event["decision"],
                "victims": [
                    {
                        **{k: v for k, v in victim.items() if k in (
                            "send_position", "component", "node_id", "edge_tokens",
                            "full_tokens_before", "swa_tokens_before", "full_lock", "swa_lock",
                            "execution",
                        )},
                        "prior_protected_endpoint_membership": describe_protected_victim(
                            manager, victim["node_id"], prior_records
                        ),
                    }
                    for victim in request_victims
                ],
            }
            break
    pre_cleanup_ledger = manager.protected_ledger_check() if results else manager.protected_counts()
    cleanup = manager.cleanup()
    mapping = i._actual_swa_mapping_audit(cache, allocator)
    conservation = {
        "allocator_byte_accounting_errors": allocator.verify_byte_accounting(),
        "full_protected_after_cleanup": cache.tree_core.component_protected_size(
            d.ComponentType.FULL
        ),
        "swa_protected_after_cleanup": cache.tree_core.component_protected_size(
            d.ComponentType.SWA
        ),
        "request_rows_available": cache.req_to_token_pool.available_size(),
        "expected_request_rows": CLIENTS,
        "mapping": mapping,
    }
    if full_run and first_failure is None:
        expected_oracle = {"E": 9_533_447, "F": 9_727_247}[condition]
        actual_oracle = sum(x["oracle_tokens"] for x in results)
        if len(results) != FULL_LIMIT or actual_oracle != expected_oracle:
            raise AssertionError(
                f"full fixture result mismatch: requests={len(results)}/{FULL_LIMIT}, "
                f"Oracle={actual_oracle}/{expected_oracle}"
            )
        if (
            conservation["request_rows_available"] != CLIENTS
            or conservation["allocator_byte_accounting_errors"]
            or conservation["mapping"]["all_live_tree_ref_owner_mapping_failures"]
            or conservation["mapping"]["unpairable_swa_references"]
        ):
            raise AssertionError(f"full-run final conservation failed: {conservation}")
    return {
        "condition": condition,
        "runtime": runtime,
        "requested_limit": limit,
        "completed_requests": len(results),
        "first_failure": first_failure,
        "all_requests_exact": len(results) == limit and first_failure is None,
        "rows": results,
        "endpoint_events": manager.events,
        "native_joint_victims": victim_events,
        "reclaims": evictions,
        "round_summaries": round_summaries,
        "cleanup": cleanup,
        "protected_ledger_before_cleanup": pre_cleanup_ledger,
        "conservation": conservation,
    }


def _fixture_identity_check(fixture: list[dict], order: list[dict]) -> None:
    if len(order) != FULL_LIMIT or len(fixture) not in (3, FULL_LIMIT):
        raise AssertionError(f"unexpected fixture/order cardinality {len(fixture)}/{len(order)}")
    seen = set()
    for item in fixture:
        position = int(item["send_position"])
        if position < 0 or position >= len(order) or position in seen:
            raise AssertionError(f"invalid or duplicate frozen send position {position}")
        seen.add(position)
        expected = order[position]
        if (
            int(expected["client"]) != int(item["client"])
            or int(expected["len"]) != len(item["prompt"])
            or expected["sha"] != item["prompt_sha"]
            or _hash(item["prompt"]) != item["prompt_sha"]
        ):
            raise AssertionError(f"frozen M06 identity/hash mismatch at send {position}")


def _phase_rows(phase: str, fixture: list[dict]) -> list[dict]:
    if phase == "mechanism":
        if len(fixture) != 3:
            raise AssertionError(f"mechanism phase requires its reduced 3-row chain, got {len(fixture)}")
        return fixture
    if phase == "short":
        if len(fixture) != FULL_LIMIT:
            raise AssertionError(f"short phase requires the verified 800-row fixture, got {len(fixture)}")
        return fixture[:LIMIT]
    if phase == "full":
        if len(fixture) != FULL_LIMIT:
            raise AssertionError(f"full phase requires 800 rows, got {len(fixture)}")
        return fixture
    raise ValueError(f"phase {phase!r} has no business request rows")


def _lcp(left: list[int], right: list[int]) -> int:
    i = 0
    while i < min(len(left), len(right)) and left[i] == right[i]:
        i += 1
    return i


def _switch_item(
    template: dict, prompt: list[int], output: list[int], send: int,
    history: list[list[int]], client: int,
) -> dict:
    item = dict(template)
    oracle = max((_lcp(prior, prompt) for prior in history), default=0)
    item.update({
        "send_position": send,
        "client": client,
        "round": send,
        "prompt": list(prompt),
        "output": list(output),
        "prompt_sha": _hash(prompt),
        "oracle_tokens": oracle,
        "oracle_same_client_tokens": oracle,
        "oracle_cross_client_tokens": 0,
    })
    return item


def _endpoint_mode_switch_case(direction: str, template_rows: list[dict]) -> dict:
    """Exercise real Req matching across P->D and D->P endpoint mode changes."""
    cache, allocator, _runtime = build_native_cache()
    manager = EndpointManager(cache, allocator)
    evictions: list[dict] = []
    victim_events: list[dict] = []
    capture_state = {"item": template_rows[0]}
    attach_joint_victim_capture(cache, capture_state, victim_events, detailed=False)
    prompt = list(template_rows[0]["prompt"])
    outputs = [list(x["output"]) for x in template_rows[:3]]
    if direction == "P-to-D":
        prompt_after_P = list(template_rows[1]["prompt"])
        prompts = [prompt, prompt_after_P, prompt_after_P + outputs[1][:-1] + [prompt[0]]]
        expected = ["conservative-dual", "exact-previous-P", "exact-previous-D"]
    elif direction == "D-to-P":
        prior_d = prompt + outputs[0][:-1]
        divergence = prompt[0] if prompt[0] != outputs[1][0] else prompt[1]
        prompts = [prompt, prior_d + [prompt[0]], prior_d + [prompt[0], divergence]]
        expected = ["conservative-dual", "exact-previous-D", "exact-previous-P"]
    else:
        raise ValueError(direction)
    histories: list[list[int]] = []
    steps = []
    for n, tokens in enumerate(prompts):
        item = _switch_item(
            template_rows[n], tokens, outputs[n], n, histories,
            client=int(template_rows[0]["client"]),
        )
        capture_state["item"] = item
        row = _run_one(cache, allocator, item, evictions)
        if row["full_hit_tokens"] != row["oracle_tokens"] or row["joint_prefix_tokens"] != row["oracle_tokens"]:
            raise AssertionError(
                f"mode switch {direction}/{n}: oracle/full/joint="
                f"{row['oracle_tokens']}/{row['full_hit_tokens']}/{row['joint_prefix_tokens']}"
            )
        event = manager.after_request(item, row, compact=True)
        if event["decision"] != expected[n]:
            raise AssertionError(f"mode switch {direction}/{n} chose {event['decision']}, expected {expected[n]}")
        if not row["lock_returned_after_release"] or row["decode_owned_tokens_after_release"] != 0:
            raise AssertionError(f"request ownership leaked during {direction}/{n}")
        steps.append({
            "step": n,
            "oracle_full_joint": [row["oracle_tokens"], row["full_hit_tokens"], row["joint_prefix_tokens"]],
            "decision": event["decision"],
            "record_count": manager.protected_counts()["records"],
            "protected_counts": manager.protected_counts(),
        })
        histories.append(list(tokens) + list(item["output"][:-1]))
    ledger = manager.protected_ledger_check()
    cleanup = manager.cleanup()
    mapping = i._actual_swa_mapping_audit(cache, allocator)
    if cleanup["remaining_records"] or cleanup["full_protected_after_cleanup"] or cleanup["swa_protected_after_cleanup"]:
        raise AssertionError(f"mode-switch protection leak: {cleanup}")
    if mapping["all_live_tree_ref_owner_mapping_failures"]:
        raise AssertionError("mode-switch current owner mapping audit failed")
    result = {
        "direction": direction,
        "steps": steps,
        "protected_ledger_before_cleanup": ledger,
        "cleanup": cleanup,
        "mapping_errors": mapping["all_live_tree_ref_owner_mapping_failures"],
    }
    del manager, cache, allocator
    gc.collect()
    if _SPARSE_ARENA_BACKINGS:
        _SPARSE_ARENA_BACKINGS.pop()
        _SPARSE_ARENA_POINTERS.clear()
    return result


def _mode_switch_cell(fixture: list[dict]) -> dict:
    first_client = int(fixture[0]["client"])
    template_rows = [x for x in fixture if int(x["client"]) == first_client][:3]
    if len(template_rows) != 3:
        raise AssertionError("mode-switch fixture lacks three same-client records")
    return {
        "P_to_D": _endpoint_mode_switch_case("P-to-D", template_rows),
        "D_to_P": _endpoint_mode_switch_case("D-to-P", template_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("mechanism", "short", "full", "switches"), required=True)
    parser.add_argument("--condition", choices=("E", "F", "both"), default="both")
    parser.add_argument("--out", type=Path, default=RUN_ROOT)
    parser.add_argument("--fixture-cache", type=Path)
    parser.add_argument("--prepare-fixture-only", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    conditions = ("E", "F") if args.condition == "both" else (args.condition,)
    if args.prepare_fixture_only:
        if args.fixture_cache is None:
            parser.error("--prepare-fixture-only requires --fixture-cache")
        for condition in conditions:
            fixture, order = _prepared_fixture(condition)
            if args.phase == "mechanism":
                chosen_client = fixture[0]["client"]
                fixture = [
                    item for item in fixture if item["client"] == chosen_client
                ][:3]
            payload = {
                "condition": condition,
                "fixture_requests_verified": 800,
                "m06_order_requests": len(order),
                "fixture": fixture,
                "m06_order": order,
            }
            args.fixture_cache.parent.mkdir(parents=True, exist_ok=True)
            with args.fixture_cache.open("wb") as stream:
                pickle.dump(payload, stream, protocol=pickle.HIGHEST_PROTOCOL)
            print(json.dumps({
                "stage": "prepared_fixture_saved",
                "condition": condition,
                "verified_fixture_requests": 800,
                "retained_requests": len(fixture),
                "cache": str(args.fixture_cache),
            }), flush=True)
        return
    output = {
        "goal": "T007-K",
        "baseline": "f9d7b0a858b25350cdcfdbaddac192538e130d00",
        "phase": args.phase,
        "request_limit_per_condition": 3 if args.phase == "mechanism" else (LIMIT if args.phase == "short" else FULL_LIMIT),
        "fixture_requests": 800,
        "fixture_order_and_prompt_hashes_verified": None,
        "conditions": {},
    }
    for condition in conditions:
        if args.fixture_cache is None:
            fixture, m06_order = _prepared_fixture(condition)
        else:
            with args.fixture_cache.open("rb") as stream:
                payload = pickle.load(stream)
            if payload["condition"] != condition:
                raise AssertionError("prepared fixture condition mismatch")
            fixture = payload["fixture"]
            m06_order = payload["m06_order"]
            expected_rows = 3 if args.phase == "mechanism" else FULL_LIMIT
            if len(fixture) != expected_rows or payload["fixture_requests_verified"] != 800:
                raise AssertionError("prepared fixture cardinality/identity manifest mismatch")
        output["fixture_order_and_prompt_hashes_verified"] = True
        _fixture_identity_check(fixture, m06_order)
        if args.phase == "mechanism":
            chosen_client = fixture[0]["client"]
            fixture = [item for item in fixture if item["client"] == chosen_client]
            _trim_python_heap()
            print(
                json.dumps({
                    "stage": "mechanism_fixture_reduced",
                    "condition": condition,
                    "verified_fixture_requests": 800,
                    "retained_chain_requests": len(fixture),
                }),
                flush=True,
            )
            output["conditions"][condition] = _mechanism_cell(
                condition, fixture, args.out
            )
            output["conditions"][condition]["shared_prefix_and_mode_switch"] = (
                _shared_prefix_and_switch_case(condition, fixture[0])
            )
        elif args.phase == "switches":
            output["conditions"][condition] = _mode_switch_cell(fixture)
        else:
            print(
                json.dumps({"stage": "short_fixture_ready", "condition": condition, "requests": len(fixture)}),
                flush=True,
            )
            limit = FULL_LIMIT if args.phase == "full" else LIMIT
            execution_rows = _phase_rows(args.phase, fixture)
            output["conditions"][condition] = _short_cell(
                condition,
                execution_rows,
                m06_order,
                args.out,
                limit=limit,
                full_run=args.phase == "full",
            )
    path = args.out / f"{args.phase}-{args.condition}.json"
    path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "output": str(path),
        "conditions": {
            k: {
                "completed_requests": v.get("completed_requests", len(v.get("requests", []))),
                "first_failure": v.get("first_failure"),
                "cleanup": v.get("cleanup"),
            }
            for k, v in output["conditions"].items()
        },
    }, sort_keys=True))


if __name__ == "__main__":
    main()
