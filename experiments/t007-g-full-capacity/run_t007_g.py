#!/usr/bin/env python3
"""Bounded CPU replay of T007-D E/F with physical-slot window accounting."""

from __future__ import annotations

import argparse
import importlib.util
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D_DRIVER = ROOT / "experiments/t007-d-equal-budget/run_t007_d.py"
sys.path.insert(0, str(ROOT / "python"))

_spec = importlib.util.spec_from_file_location("t007_d_driver", D_DRIVER)
d = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = d
_spec.loader.exec_module(d)

import torch

from sglang.srt.mem_cache.common import checkpoint_kv_cache, release_kv_cache
from sglang.srt.mem_cache.allocation import retire_window
from sglang.srt.mem_cache.unified_cache.component_type import ComponentType

FOCUS_SENDS: set[int] = set()
SNAPSHOT_SENDS = {40, 41, 42}


def _slot_values(core, node_id, component):
    value = core.get_component_device_value(node_id, component)
    return [] if value is None else [int(x) for x in value.tolist()]


def snapshot(cache, allocator, *, req=None, item=None, stage=""):
    """Read Rust TreeCore and pools without issuing match_prefix or touching LRU."""
    core = cache.tree_core
    full_lru = core.get_component_device_lru_node_ids(ComponentType.FULL)
    swa_lru = core.get_component_device_lru_node_ids(ComponentType.SWA)
    full_rank = {node: rank for rank, node in enumerate(full_lru)}
    swa_rank = {node: rank for rank, node in enumerate(swa_lru)}
    root = cache.root_node_handle()
    nodes = {}
    for node_id in core.get_all_node_ids():
        node_id = int(node_id)
        if node_id == root:
            continue
        full = _slot_values(core, node_id, ComponentType.FULL)
        swa = _slot_values(core, node_id, ComponentType.SWA)
        nodes[node_id] = {
            "parent": core.get_parent_node_id(node_id),
            "edge": [int(x) for x in core.get_node_token_ids(node_id)],
            "full": full,
            "swa": swa,
            "full_lock": core.get_component_device_lock_ref(node_id, ComponentType.FULL),
            "swa_lock": core.get_component_device_lock_ref(node_id, ComponentType.SWA),
            "full_lru_rank_mru0": full_rank.get(node_id),
            "swa_lru_rank_mru0": swa_rank.get(node_id),
            "full_evictable_leaf": core.is_device_evictable_leaf(node_id),
        }

    result = {
        "root_node_id": int(root),
        "stage": stage,
        "send_position": None if item is None else item["send_position"],
        "client": None if item is None else item["client"],
        "round": None if item is None else item["round"],
        "nodes": nodes,
        "full_lru_mru_to_lru": [int(x) for x in full_lru],
        "swa_lru_mru_to_lru": [int(x) for x in swa_lru],
        "allocator": {
            "full_capacity": allocator._size_full,
            "swa_capacity": allocator._size_swa,
            "full_available": allocator.full_available_size(),
            "swa_available": allocator.swa_available_size(),
        },
        "tree_ledger": {
            "full_evictable": core.component_evictable_size(ComponentType.FULL),
            "full_protected": core.component_protected_size(ComponentType.FULL),
            "swa_evictable": core.component_evictable_size(ComponentType.SWA),
            "swa_protected": core.component_protected_size(ComponentType.SWA),
        },
    }
    if req is not None:
        row_len = req.kv.kv_allocated_len
        row = cache.req_to_token_pool.req_to_token[
            req.kv.req_pool_idx, :row_len
        ].to(torch.int64)
        lo = req.kv.cache_protected_len
        own_full = [int(x) for x in row[lo:row_len].tolist()]
        own_swa = []
        if row_len > lo:
            window_ids = cache.kv_storage().window_ids("swa", row[lo:row_len])
            dead = max(lo, req.kv.get_evicted_seqlen("swa"))
            own_swa = [int(x) for x in window_ids[dead - lo :].tolist()]
        result["active_request"] = {
            "rid": req.rid,
            "allocated_len": row_len,
            "committed_len": req.kv.kv_committed_len,
            "protected_len": lo,
            "swa_evicted_seqlen": req.kv.get_evicted_seqlen("swa"),
            "full_owned_slots": own_full,
            "swa_owned_slots": own_swa,
        }
    return result


def _walk_endpoint(snapshot_data, tokens):
    nodes = snapshot_data["nodes"]

    def node_info(node_id):
        return nodes[node_id] if node_id in nodes else nodes[str(node_id)]

    children = defaultdict(list)
    for node_id, info in nodes.items():
        children[int(info["parent"])].append(int(node_id))
    offset = 0
    parent = int(snapshot_data["root_node_id"])
    path = []
    while offset < len(tokens):
        found = None
        for node_id in children[parent]:
            edge = node_info(node_id)["edge"]
            take = min(len(edge), len(tokens) - offset)
            if edge[:take] == tokens[offset : offset + take]:
                found = node_id, take
                break
        if found is None:
            break
        node_id, take = found
        path.append((node_id, offset, take))
        offset += take
        if take < len(node_info(node_id)["edge"]):
            break
        parent = node_id
    return offset, path


def analyze_windows(snap, endpoint_specs, window):
    """Offline-only attribution; output is never fed into matching or eviction."""
    nodes = snap["nodes"]
    endpoints = []
    required_ids = set()
    endpoint_owners = defaultdict(set)
    per_endpoint = {}
    for spec in endpoint_specs:
        tokens = spec["tokens"]
        start = max(0, len(tokens) - window)
        matched, path = _walk_endpoint(snap, tokens)
        slots = set()
        covered_positions = set()
        for node_id, absolute_start, take in path:
            info = nodes[node_id] if node_id in nodes else nodes[str(node_id)]
            edge_len = len(info["edge"])
            value_len = len(info["swa"])
            value_start = absolute_start + max(0, edge_len - value_len)
            for pos in range(max(start, value_start), min(absolute_start + take, len(tokens))):
                if pos >= matched:
                    continue
                within = pos - value_start
                if 0 <= within < value_len:
                    slot = info["swa"][within]
                    slots.add(slot)
                    covered_positions.add(pos)
        owner = f"c{spec['client']:02d}:{spec['kind']}"
        for slot in slots:
            required_ids.add(slot)
            endpoint_owners[slot].add(owner)
        per_endpoint[owner] = {
            "tokens_in_window": len(tokens) - start,
            "path_tokens_present": matched,
            "resident_window_tokens": len(covered_positions),
            "unique_physical_slots": len(slots),
            "matched_path_node_ids": [node_id for node_id, _, _ in path],
            "resident_physical_slot_ids": sorted(slots),
            "missing_or_tombstoned_window_positions": max(0, len(tokens) - start - len(covered_positions)),
        }
        endpoints.append(owner)

    all_values = defaultdict(list)
    for node_id, info in nodes.items():
        for offset, slot in enumerate(info["swa"]):
            position = len(info["edge"]) - len(info["swa"]) + offset
            all_values[slot].append((node_id, position, info))
    duplicate_slots = {slot: rows for slot, rows in all_values.items() if len(rows) > 1}
    resident = set(all_values)
    outside = resident - required_ids
    locked = {
        slot
        for slot, rows in all_values.items()
        if any(row[2]["swa_lock"] > 0 for row in rows)
    }
    outside_locked = outside & locked
    outside_unlocked = outside - outside_locked
    directly_reclaimable = {
        slot
        for slot in outside_unlocked
        if any(row[2]["full_evictable_leaf"] for row in all_values[slot])
    }
    requires_split = outside_unlocked - directly_reclaimable
    return {
        "endpoints": endpoints,
        "per_endpoint": per_endpoint,
        "required_window_union_unique_physical_slots": len(required_ids),
        "endpoint_window_token_positions": sum(x["tokens_in_window"] for x in per_endpoint.values()),
        "endpoint_window_resident_positions": sum(x["resident_window_tokens"] for x in per_endpoint.values()),
        "endpoint_window_missing_positions": sum(x["missing_or_tombstoned_window_positions"] for x in per_endpoint.values()),
        "resident_unique_physical_slots": len(resident),
        "resident_slots_shared_by_multiple_endpoints": sum(
            len(owners) > 1 for owners in endpoint_owners.values()
        ),
        "resident_outside_endpoint_union": len(outside),
        "outside_locked": len(outside_locked),
        "outside_unlocked": len(outside_unlocked),
        "outside_directly_reclaimable_leaf_slots": len(directly_reclaimable),
        "outside_slots_requiring_split_or_cascade": len(requires_split),
        "duplicate_slot_references_in_tree": len(duplicate_slots),
        "duplicate_slot_reference_examples": {
            str(slot): [row[0] for row in rows[:8]]
            for slot, rows in list(duplicate_slots.items())[:10]
        },
    }


def validate_conservation(snap):
    """Reconcile TreeCore values, active request-owned slots and allocator free slots."""
    nodes = snap["nodes"]
    tree = {
        "full": [slot for row in nodes.values() for slot in row["full"]],
        "swa": [slot for row in nodes.values() for slot in row["swa"]],
    }
    ledger = snap["tree_ledger"]
    allocator = snap["allocator"]
    active = snap.get("active_request", {})
    owned = {
        "full": active.get("full_owned_slots", []),
        "swa": active.get("swa_owned_slots", []),
    }
    report = {}
    for kind in ("full", "swa"):
        unique_tree = set(tree[kind])
        unique_owned = set(owned[kind]) - unique_tree
        duplicates = len(tree[kind]) - len(unique_tree)
        tree_ledger = ledger[f"{kind}_evictable"] + ledger[f"{kind}_protected"]
        accounted = allocator[f"{kind}_available"] + tree_ledger + len(unique_owned)
        capacity = allocator[f"{kind}_capacity"]
        report[kind] = {
            "capacity": capacity,
            "allocator_available": allocator[f"{kind}_available"],
            "tree_physical_value_references": len(tree[kind]),
            "tree_unique_physical_slots": len(unique_tree),
            "tree_duplicate_references": duplicates,
            "tree_ledger_tokens": tree_ledger,
            "active_request_unique_non_tree_slots": len(unique_owned),
            "accounted_total": accounted,
            "unexplained_slots": capacity - accounted,
            "matches_capacity": accounted == capacity,
        }
    return report


def physical_reconcile(cache, allocator, req=None):
    """Physical slot de-dup and ledger reconciliation without changing LRU."""
    core = cache.tree_core
    root = cache.root_node_handle()
    resident = {"full": [], "swa": []}
    for raw_id in core.get_all_node_ids():
        node_id = int(raw_id)
        if node_id == root:
            continue
        for component, name in ((ComponentType.FULL, "full"), (ComponentType.SWA, "swa")):
            values = core.get_component_device_value(node_id, component)
            if values is not None:
                resident[name].extend(int(x) for x in values.tolist())
    active = {"full": [], "swa": []}
    if req is not None:
        end = req.kv.kv_allocated_len
        start = req.kv.cache_protected_len
        row = cache.req_to_token_pool.req_to_token[req.kv.req_pool_idx, :end].to(torch.int64)
        active["full"] = [int(x) for x in row[start:end].tolist()]
        if end > start:
            window_ids = cache.kv_storage().window_ids("swa", row[start:end])
            dead = max(start, req.kv.get_evicted_seqlen("swa"))
            active["swa"] = [int(x) for x in window_ids[dead - start:].tolist()]
    result = {}
    for name in ("full", "swa"):
        refs = resident[name]
        unique = set(refs)
        active_unique = set(active[name]) - unique
        ct = ComponentType.FULL if name == "full" else ComponentType.SWA
        ledger = core.component_evictable_size(ct) + core.component_protected_size(ct)
        available = allocator.full_available_size() if name == "full" else allocator.swa_available_size()
        capacity = allocator._size_full if name == "full" else allocator._size_swa
        accounted = len(unique) + len(active_unique) + available
        result[name] = {
            "tree_value_references": len(refs), "tree_unique_physical_slots": len(unique),
            "tree_duplicate_references": len(refs) - len(unique),
            "tree_ledger_tokens": ledger, "active_request_unique_non_tree_slots": len(active_unique),
            "allocator_available": available, "capacity": capacity,
            "accounted_unique_physical_slots": accounted,
            "ledger_matches_resident": ledger == len(refs),
            "capacity_matches": accounted == capacity,
        }
        if ledger != len(refs) or len(refs) != len(unique) or accounted != capacity:
            raise AssertionError(f"physical/ledger/capacity mismatch ({name}): {result[name]}")
    return result


def structured_path_snapshot(cache, node_id) -> list[dict]:
    """Inspector-only path detail with edge hashes and physical slot values."""
    core = cache.tree_core
    root = cache.root_node_handle()
    path = []
    node = node_id
    while node is not None and node != root:
        if not core.contains_node(node):
            path.append({"node_id": int(node), "present": False})
            break
        edge = [int(x) for x in core.get_node_token_ids(node)]
        row = d.node_snapshot(cache, node)
        row["edge_len"] = len(edge)
        row["edge_token_hash"] = hashlib.sha256(
            ",".join(map(str, edge)).encode()
        ).hexdigest()[:16]
        path.append(row)
        node = core.get_parent_node_id(node)
    return path


def _endpoints_for_state(fixture, through_send, current_send, stage):
    latest = {}
    for item in fixture[: through_send + 1]:
        latest[item["client"]] = item
    specs = []
    current = next(item for item in fixture if item["send_position"] == current_send)
    for client, item in sorted(latest.items()):
        prompt = item["prompt"]
        output = item["output"]
        if item["send_position"] == current_send and stage == "pre_pressure":
            # Current prompt is not written yet; its potential window is an
            # offline requirement descriptor only.
            specs.append({"client": client, "kind": "current-prompt", "tokens": prompt})
        else:
            specs.append({"client": client, "kind": "prompt", "tokens": prompt})
        finished = prompt + output[:-1]
        if item["send_position"] == current_send and stage not in ("finished",):
            specs.append({"client": client, "kind": "inflight-finished-target", "tokens": finished})
        else:
            specs.append({"client": client, "kind": "finished", "tokens": finished})
    return specs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--condition", choices=("E", "F"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mru", choices=("off", "on"), required=True)
    parser.add_argument("--limit", type=int, default=43)
    parser.add_argument("--full-capacity", type=int, default=893_429)
    parser.add_argument("--focus-range", type=int, nargs=2, default=None)
    parser.add_argument(
        "--scheduler-window-cadence",
        action="store_true",
        help="model production pre-decode retirement with the configured interval",
    )
    args = parser.parse_args()
    global FOCUS_SENDS
    FOCUS_SENDS = (
        set(range(args.focus_range[0], args.focus_range[1] + 1))
        if args.focus_range else {40, 41, 42}
    )
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["CUDA_VISIBLE_DEVICES"] = "1"
    switch = "SGLANG_EXPERIMENTAL_SWA_MATCH_END_MRU_SUPPRESSION"
    if args.mru == "on":
        os.environ[switch] = "1"
    else:
        os.environ.pop(switch, None)
    if torch.cuda.is_available():
        raise RuntimeError("T007-E must run with CUDA hidden")

    # T007-D E and F are fixed/continuous histories at the same capacity pair.
    full, swa = args.full_capacity, 52_480
    raw_fixture, _ = d.build_fixture()
    fixture = d.prepare_history_fixture(
        raw_fixture, continuous_history=args.condition == "F", checkpoint_on_finish=True
    )[: args.limit]
    cache, allocator = d.build_cache(full, swa)
    if allocator._size_full != full or allocator._size_swa != swa:
        raise AssertionError("replay logical capacities differ from frozen E/F")
    from sglang.srt.environ import envs

    runtime_config = {
        "out_of_window_slot_freeing_enabled": envs.SGLANG_OPT_UNIFIED_CACHE_FREE_OUT_OF_WINDOW_SLOTS.get(),
        "tree_core_backend_class": type(cache.tree_core).__name__,
        "tree_core_mro": [cls.__name__ for cls in type(cache.tree_core).__mro__],
        "actual_window": cache.components[ComponentType.SWA].slot.window,
        "retained_window": dict(cache.window_lengths()),
        "page_size": cache.page_size,
        "cpu_tensor_physical_head_dim": 1,
        "mru_experiment_env": os.environ.get(switch, "<unset>"),
        "logical_full_capacity": full,
        "logical_swa_capacity": swa,
        "full_bytes_per_token": d.FULL_BYTES_PER_TOKEN,
        "swa_bytes_per_token": d.SWA_BYTES_PER_TOKEN,
        "logical_pool_bytes": full * d.FULL_BYTES_PER_TOKEN + swa * d.SWA_BYTES_PER_TOKEN,
        "original_full_swa_budget_bytes": d.KV_BUDGET_BYTES,
        "over_original_budget_bytes": (
            full * d.FULL_BYTES_PER_TOKEN + swa * d.SWA_BYTES_PER_TOKEN - d.KV_BUDGET_BYTES
        ),
    }
    # The fixture installs RustUnifiedTreeCoreInspector, whose selected binding
    # (including the inspection feature) is the binary executing this tree.
    binary_path = Path(cache.tree_core._bindings.__file__).resolve()
    runtime_config["rust_binary_path"] = str(binary_path)
    runtime_config["rust_binary_sha256"] = hashlib.sha256(binary_path.read_bytes()).hexdigest()

    evictions = []
    context = {"item": fixture[0], "prior_items": []}
    d._attach_accounting(cache, allocator, evictions, context)
    stages = []
    victim_diffs = []
    state = {"item": None, "req": None, "decode_retire_count": 0,
             "pre_request_used": None, "peak_used": None, "max_alloc_request": {}}
    state["swa_cursor"] = None
    state["walk_step"] = {}
    global_peak_used = {"full": 0, "swa": 0}
    victim_steps = []
    capacity_events = []
    direct_victim_events = []
    request_conservation = []
    causal_observations = []
    physical_scenes = []
    real_checkpoint = d.checkpoint_kv_cache
    real_retire = d.retire_window
    real_release = d.release_kv_cache
    real_alloc_token_slots = d.alloc_token_slots
    scheduler_interval = 128

    def capture(stage, req=None):
        item = state["item"]
        snap = snapshot(cache, allocator, req=req, item=item, stage=stage)
        snap["window_analysis"] = analyze_windows(
            snap,
            _endpoints_for_state(
                fixture,
                through_send=item["send_position"],
                current_send=item["send_position"],
                stage=stage,
            ),
            d.WINDOW,
        )
        snap["capacity_conservation"] = validate_conservation(snap)
        stages.append(snap)
        return snap

    def enrich_snapshot(snap):
        item = state["item"]
        snap["window_analysis"] = analyze_windows(
            snap,
            _endpoints_for_state(
                fixture,
                through_send=item["send_position"],
                current_send=item["send_position"],
                stage=snap["stage"],
            ),
            d.WINDOW,
        )
        snap["capacity_conservation"] = validate_conservation(snap)
        return snap

    real_init_next_round = d.Req.init_next_round_input

    def init_next_round(req, *args, **kwargs):
        state["req"] = req
        state["pre_request_used"] = {
            "full": allocator._size_full - allocator.full_available_size(),
            "swa": allocator._size_swa - allocator.swa_available_size(),
        }
        state["peak_used"] = dict(state["pre_request_used"])
        state["max_alloc_request"] = {"full": 0, "swa": 0}
        return real_init_next_round(req, *args, **kwargs)

    def checkpoint(req, tree_cache):
        real_checkpoint(req, tree_cache)
        item = state["item"]
        if item is not None and item["send_position"] in SNAPSHOT_SENDS:
            if req.extend_end >= len(item["prompt"]):
                capture("after_prefill", req)

    def retire(req, frontier, tree_cache, **kwargs):
        if not args.scheduler_window_cadence:
            real_retire(req, frontier, tree_cache, **kwargs)
        item = state["item"]
        if item is not None and item["send_position"] in SNAPSHOT_SENDS:
            state["decode_retire_count"] += 1
            if state["decode_retire_count"] == d.OUTPUT_LEN - 1:
                capture("after_decode_retirement", req)

    def allocate_slots(tree_cache, num_tokens):
        req = state["req"]
        item = state["item"]
        if (
            args.scheduler_window_cadence
            and req is not None
            and item is not None
            and num_tokens == 1
        ):
            # In production `maybe_evict_swa` runs before each decode allocation
            # and evaluates `req.seqlen - 1`; the D helper invokes retirement
            # after allocation. Move the equivalent frontier here and retain
            # the production default eviction interval (128).
            real_retire(
                req,
                len(item["prompt"]) + len(req.output_ids),
                tree_cache,
                eviction_interval=scheduler_interval,
            )
        result = real_alloc_token_slots(tree_cache, num_tokens)
        if item is not None:
            used = {
                "full": allocator._size_full - allocator.full_available_size(),
                "swa": allocator._size_swa - allocator.swa_available_size(),
            }
            for name in ("full", "swa"):
                state["peak_used"][name] = max(state["peak_used"][name], used[name])
                global_peak_used[name] = max(global_peak_used[name], used[name])
            state["max_alloc_request"]["full"] = max(
                state["max_alloc_request"]["full"], num_tokens
            )
            state["max_alloc_request"]["swa"] = max(
                state["max_alloc_request"]["swa"], min(d.WINDOW, num_tokens)
            )
        return result

    def release(req, tree_cache, *, checkpoint=True):
        result = real_release(req, tree_cache, checkpoint=checkpoint)
        item = state["item"]
        core = tree_cache.tree_core
        full_e = core.component_evictable_size(ComponentType.FULL)
        full_p = core.component_protected_size(ComponentType.FULL)
        swa_e = core.component_evictable_size(ComponentType.SWA)
        swa_p = core.component_protected_size(ComponentType.SWA)
        full_avail = allocator.full_available_size()
        swa_avail = allocator.swa_available_size()
        conservation = {
            "full": {"evictable": full_e, "protected": full_p, "available": full_avail,
                     "capacity": allocator._size_full,
                     "accounted": full_e + full_p + full_avail},
            "swa": {"evictable": swa_e, "protected": swa_p, "available": swa_avail,
                    "capacity": allocator._size_swa,
                    "accounted": swa_e + swa_p + swa_avail},
        }
        for name, pool in conservation.items():
            if pool["accounted"] != pool["capacity"] or pool["protected"] != 0:
                raise AssertionError(f"post-release {name} capacity does not reconcile: {pool}")
        if req.lock is not None or req.kv.holds_kv:
            raise AssertionError("post-release request retained lock/KV ownership")
        request_conservation.append({
            "send_position": item["send_position"], "client": item["client"],
            "round": item["round"], **conservation,
            "lock_released": req.lock is None, "request_kv_released": not req.kv.holds_kv,
            "pre_request_used": state["pre_request_used"],
            "peak_used": state["peak_used"],
            "peak_extra_used": {
                name: state["peak_used"][name] - state["pre_request_used"][name]
                for name in ("full", "swa")
            },
            "largest_single_allocation_call": state["max_alloc_request"],
        })
        if item is not None and item["send_position"] in SNAPSHOT_SENDS:
            capture("after_finished_checkpoint_and_release")
        return result

    d.checkpoint_kv_cache = checkpoint
    d.retire_window = retire
    d.release_kv_cache = release
    d.alloc_token_slots = allocate_slots

    d.Req.init_next_round_input = init_next_round

    core = cache.tree_core
    real_evict_step = core.evict_device_next_node

    def tracked_evict_step(component_type, tracker):
        item = state["item"]
        if item is None or item["send_position"] not in FOCUS_SENDS:
            return real_evict_step(component_type, tracker)
        lru = core.get_component_device_lru_node_ids(component_type)
        ranks = {node: rank for rank, node in enumerate(lru)}
        ledger_before = {
            str(ct): {
                "evictable": core.component_evictable_size(ct),
                "protected": core.component_protected_size(ct),
            }
            for ct in (ComponentType.FULL, ComponentType.SWA)
        }
        selected_before = None
        selected_index = None
        if component_type == ComponentType.SWA and lru:
            cursor = state["swa_cursor"]
            if cursor not in ranks:
                cursor = None
            if cursor is not None:
                selected_index = ranks[cursor]
                # The Rust SWA walker skips nodes locked on its own component.
                while selected_index >= 0 and core.get_component_device_lock_ref(
                    lru[selected_index], ComponentType.SWA
                ) > 0:
                    selected_index -= 1
            else:
                selected_index = len(lru) - 1
                while selected_index >= 0 and core.get_component_device_lock_ref(
                    lru[selected_index], ComponentType.SWA
                ) > 0:
                    selected_index -= 1
            if selected_index >= 0:
                selected = lru[selected_index]
                selected_before = {
                    "node_id": int(selected), "rank_mru0": selected_index,
                    "parent": int(core.get_parent_node_id(selected)),
                    "children": [int(x) for x in core.get_child_node_ids(selected)],
                    "edge_len": len(core.get_node_token_ids(selected)),
                    "full": _slot_values(core, selected, ComponentType.FULL),
                    "swa": _slot_values(core, selected, ComponentType.SWA),
                    "full_lock": core.get_component_device_lock_ref(selected, ComponentType.FULL),
                    "swa_lock": core.get_component_device_lock_ref(selected, ComponentType.SWA),
                    "effective_priority": {"policy": "lru", "rank_mru0": selected_index},
                }
        result = real_evict_step(component_type, tracker)
        state["active_component"] = str(component_type)
        step_index = state["walk_step"].get(str(component_type), 0)
        state["walk_step"][str(component_type)] = step_index + 1
        state["active_walk_step"] = step_index
        if component_type == ComponentType.SWA and selected_index is not None:
            if selected_index >= 0 and result.node_id is not None and int(result.node_id) != int(lru[selected_index]):
                raise AssertionError(
                    f"SWA cursor reconstruction disagrees with returned leaf: "
                    f"{lru[selected_index]} != {result.node_id}"
                )
            state["swa_cursor"] = lru[selected_index - 1] if selected_index > 0 else None
        node_id = result.node_id
        candidate = None
        if node_id is not None and core.contains_node(node_id):
            candidate = {
                "node_id": node_id,
                "lru_rank_mru0_before_step": ranks.get(node_id),
                "edge": [int(x) for x in core.get_node_token_ids(node_id)],
                "full": _slot_values(core, node_id, ComponentType.FULL),
                "swa": _slot_values(core, node_id, ComponentType.SWA),
                "full_lock": core.get_component_device_lock_ref(node_id, ComponentType.FULL),
                "swa_lock": core.get_component_device_lock_ref(node_id, ComponentType.SWA),
                "evictable_leaf_before_leaf_drain": core.is_device_evictable_leaf(node_id),
            }
        victim_steps.append({
            "send_position": item["send_position"],
            "client": item["client"],
            "component": str(component_type),
            "candidate_or_split_node": candidate,
            "returned_node_id": node_id,
            "made_progress": result.made_progress,
            "unbacked_tokens": result.unbacked_tokens,
            "component_evictable_before": ledger_before,
            "component_state_after": {
                str(ct): {
                    "evictable": core.component_evictable_size(ct),
                    "protected": core.component_protected_size(ct),
                }
                for ct in (ComponentType.FULL, ComponentType.SWA)
            },
            "tracker_delta": {str(k): v for k, v in result.tracker.items()},
            "swa_selected_before": selected_before,
            "swa_inline_tombstone": (
                component_type == ComponentType.SWA
                and result.node_id is None
                and result.made_progress
            ),
            "eviction_walk_step_index": step_index,
        })
        return result

    core.evict_device_next_node = tracked_evict_step

    real_evict_leaf = cache._evict_device_leaf

    def tracked_evict_leaf(node_id, tracker):
        item = state["item"]
        if item is None or item["send_position"] not in FOCUS_SENDS:
            return real_evict_leaf(node_id, tracker)
        before = {
            "node_id": int(node_id),
            "parent": int(core.get_parent_node_id(node_id)),
            "children": [int(x) for x in core.get_child_node_ids(node_id)],
            "edge_len": len(core.get_node_token_ids(node_id)),
            "edge_token_hash": hashlib.sha256(
                ",".join(map(str, core.get_node_token_ids(node_id))).encode()
            ).hexdigest()[:16],
            "full": _slot_values(core, node_id, ComponentType.FULL),
            "swa": _slot_values(core, node_id, ComponentType.SWA),
            "full_lock": core.get_component_device_lock_ref(node_id, ComponentType.FULL),
            "swa_lock": core.get_component_device_lock_ref(node_id, ComponentType.SWA),
            "full_lru_rank_mru0": (
                core.get_component_device_lru_node_ids(ComponentType.FULL).index(node_id)
                if core.is_node_in_device_lru(node_id, ComponentType.FULL) else None
            ),
            "swa_lru_rank_mru0": (
                core.get_component_device_lru_node_ids(ComponentType.SWA).index(node_id)
                if core.is_node_in_device_lru(node_id, ComponentType.SWA) else None
            ),
            # The frozen Inspector API does not expose Node::priority.
            "priority": "node_priority_not_exposed_by_frozen_inspector_api",
            "effective_priority": {"policy": "lru", "rank_mru0": None},
        }
        rank_key = (
            "full_lru_rank_mru0"
            if state.get("active_component") == str(ComponentType.FULL)
            else "swa_lru_rank_mru0"
        )
        before["effective_priority"]["rank_mru0"] = before[rank_key]
        ledger_before = {
            str(ct): core.component_evictable_size(ct)
            for ct in (ComponentType.FULL, ComponentType.SWA)
        }
        tracker_before = {str(k): int(v) for k, v in tracker.items()}
        backup = real_evict_leaf(node_id, tracker)
        tracker_after = {str(k): int(v) for k, v in tracker.items()}
        ledger_after = {
            str(ct): core.component_evictable_size(ct)
            for ct in (ComponentType.FULL, ComponentType.SWA)
        }
        direct_victim_events.append({
            "send_position": item["send_position"], "client": item["client"],
            "round": item["round"], "walk_component": state.get("active_component"),
            "eviction_walk_step_index": state.get("active_walk_step"),
            "victim_before": before,
            "existing_finished_endpoint_owners": [
                {"client": int(client), "send_position": prior.get("send_position"),
                 "round": prior.get("round")}
                for client, prior in previous.items()
                if any(int(row["node_id"]) == int(node_id)
                       for row in (prior.get("finish_path_after_release") or []))
            ],
            "victim_node_exists_after": bool(core.contains_node(node_id)),
            "ledger_before": ledger_before, "ledger_after": ledger_after,
            "tracker_before": tracker_before, "tracker_after": tracker_after,
            "tracker_delta": {k: tracker_after.get(k, 0) - tracker_before.get(k, 0)
                              for k in tracker_after},
            "deferred_backup": backup is not None,
        })
        return backup

    cache._evict_device_leaf = tracked_evict_leaf

    original_evict_for_alloc = cache.evict_for_alloc
    pressure_counts = defaultdict(int)

    def tracked_evict_for_alloc(demand):
        item = state["item"]
        if item is None:
            return original_evict_for_alloc(demand)
        state["swa_cursor"] = None
        state["walk_step"] = {}
        full_available_before = allocator.full_available_size()
        swa_available_before = allocator.swa_available_size()
        full_short = demand.full_tokens > full_available_before
        swa_short = any(
            tokens > swa_available_before
            for tokens in demand.window_tokens.values()
        )
        should_capture = full_short or swa_short
        pressure_index = (
            pressure_counts[item["send_position"]]
            if should_capture and item["send_position"] in (FOCUS_SENDS | SNAPSHOT_SENDS)
            else None
        )
        if should_capture:
            capacity_events.append({
                "send_position": item["send_position"],
                "client": item["client"],
                "round": item["round"],
                "demand_full_tokens": demand.full_tokens,
                "demand_window_tokens": dict(demand.window_tokens),
                "full_available_before": full_available_before,
                "swa_available_before": swa_available_before,
                "full_short_before": full_short,
                "swa_short_before": swa_short,
                "full_shortfall_tokens": max(0, demand.full_tokens - full_available_before),
                "swa_shortfall_tokens": {
                    name: max(0, tokens - swa_available_before)
                    for name, tokens in demand.window_tokens.items()
                },
            })
            if pressure_index is not None:
                pressure_counts[item["send_position"]] += 1
        key_full_pressure = (
            item["send_position"] in FOCUS_SENDS
            and full_short
            and not any(x.get("kind") == "first_full_pressure" for x in physical_scenes)
        )
        if key_full_pressure:
            physical_scenes.append({
                "send_position": item["send_position"], "client": item["client"],
                "round": item["round"], "kind": "first_full_pressure",
                "stage": "before_eviction", "demand_full": demand.full_tokens,
                "demand_windows": dict(demand.window_tokens),
                "full_available": full_available_before, "swa_available": swa_available_before,
                "full_shortfall": max(0, demand.full_tokens - full_available_before),
                "swa_shortfall": {
                    name: max(0, tokens - swa_available_before)
                    for name, tokens in demand.window_tokens.items()
                },
                "physical": physical_reconcile(cache, allocator, state["req"]),
            })
        if item["send_position"] not in SNAPSHOT_SENDS:
            result = original_evict_for_alloc(demand)
            if should_capture:
                capacity_events[-1].update({
                    "full_evicted_tokens": result.num_tokens_evicted,
                    "window_evicted_tokens": dict(result.window_num_tokens_evicted),
                    "full_available_after": allocator.full_available_size(),
                    "swa_available_after": allocator.swa_available_size(),
                })
            if key_full_pressure:
                physical_scenes.append({
                    "send_position": item["send_position"], "client": item["client"],
                    "round": item["round"], "kind": "first_full_pressure",
                    "stage": "after_eviction_before_allocation",
                    "full_available": allocator.full_available_size(),
                    "swa_available": allocator.swa_available_size(),
                    "full_evicted": result.num_tokens_evicted,
                    "window_evicted": dict(result.window_num_tokens_evicted),
                    "physical": physical_reconcile(cache, allocator, state["req"]),
                })
            return result
        stage_suffix = "" if pressure_index == 0 else f"_{pressure_index + 1}"
        before = (
            enrich_snapshot(snapshot(cache, allocator, req=state["req"], item=item, stage=f"before_evict_for_alloc{stage_suffix}"))
            if should_capture
            else None
        )
        result = original_evict_for_alloc(demand)
        if should_capture:
            capacity_events[-1].update({
                "full_evicted_tokens": result.num_tokens_evicted,
                "window_evicted_tokens": dict(result.window_num_tokens_evicted),
            })
        after = (
            enrich_snapshot(snapshot(cache, allocator, req=state["req"], item=item, stage=f"after_evict_for_alloc{stage_suffix}"))
            if should_capture
            else None
        )
        if not should_capture:
            return result
        stages.extend((before, after))
        before_ids = {int(node): row for node, row in before["nodes"].items()}
        after_ids = {int(node): row for node, row in after["nodes"].items()}
        changed = []
        for node_id in sorted(before_ids.keys() | after_ids.keys()):
            b = before_ids.get(node_id)
            a = after_ids.get(node_id)
            if b is None or a is None or b["full"] != a["full"] or b["swa"] != a["swa"]:
                changed.append({"node_id": node_id, "before": b, "after": a})
        victim_diffs.append({
            "send_position": item["send_position"],
            "pressure_index": pressure_index,
            "client": item["client"],
            "round": item["round"],
            "demand": {"full_tokens": demand.full_tokens, "window_tokens": dict(demand.window_tokens)},
            "full_available_before": before["allocator"]["full_available"],
            "swa_available_before": before["allocator"]["swa_available"],
            "full_short_before": full_short,
            "swa_short_before": swa_short,
            "full_evicted": result.num_tokens_evicted,
            "window_evicted": dict(result.window_num_tokens_evicted),
            "changed_nodes": changed,
            "swa_lru_before_mru_to_lru": before["swa_lru_mru_to_lru"],
            "swa_lru_after_mru_to_lru": after["swa_lru_mru_to_lru"],
            "full_lru_before_mru_to_lru": before["full_lru_mru_to_lru"],
            "full_lru_after_mru_to_lru": after["full_lru_mru_to_lru"],
        })
        return result

    cache.evict_for_alloc = tracked_evict_for_alloc
    previous = {}
    rows = []
    try:
        for item in fixture:
            context["item"] = item
            context["prior_items"] = fixture[: item["send_position"]]
            state["item"] = item
            state["req"] = None
            state["decode_retire_count"] = 0
            if item["send_position"] in SNAPSHOT_SENDS:
                capture("pre_pressure")
            before_events = len(evictions)
            prior = previous.get(item["client"])
            prior_finish_path_before_match = (
                structured_path_snapshot(cache, prior["match_node_id"])
                if prior and core.contains_node(prior["match_node_id"]) else None
            )
            observed_match = []
            original_cache_match = cache.match_prefix
            inspect_lru_order = item["send_position"] in FOCUS_SENDS

            def record_match(params):
                physical_before_match = (
                    physical_reconcile(cache, allocator)
                    if item["send_position"] == 699 else None
                )
                before_lru = (
                    [int(x) for x in core.get_component_device_lru_node_ids(ComponentType.SWA)]
                    if inspect_lru_order
                    else None
                )
                result = original_cache_match(params)
                if item["send_position"] == 699:
                    physical_scenes.append({
                        "send_position": item["send_position"], "client": item["client"],
                        "round": item["round"], "kind": "first_joint_loss_match",
                        "stage": "before_match", "physical": physical_before_match,
                        "oracle_tokens": item["oracle_tokens"],
                        "full_hit": int(result.full_kv_hit_length),
                        "joint_hit": int(result.device_prefix_len),
                    })
                    physical_scenes.append({
                        "send_position": item["send_position"], "client": item["client"],
                        "round": item["round"], "kind": "first_joint_loss_match",
                        "stage": "after_match", "physical": physical_reconcile(cache, allocator),
                        "oracle_tokens": item["oracle_tokens"],
                        "full_hit": int(result.full_kv_hit_length),
                        "joint_hit": int(result.device_prefix_len),
                    })
                after_lru = (
                    [int(x) for x in core.get_component_device_lru_node_ids(ComponentType.SWA)]
                    if inspect_lru_order
                    else None
                )
                observed_match.append({
                    "Q_aligned_match_atoms": len(params.key),
                    "H_joint_device_hit_tokens": int(result.device_prefix_len),
                    "W": cache.components[ComponentType.SWA].slot.window,
                    "P": cache.page_size,
                    "full_kv_hit_length": int(result.full_kv_hit_length),
                    "swa_match_end_mru_suppressed": bool(result.swa_match_end_mru_suppressed),
                    "swa_lru_before_mru_to_lru": before_lru,
                    "swa_lru_after_match_mru_to_lru": after_lru,
                })
                return result

            cache.match_prefix = record_match
            try:
                row = d.run_request(
                cache,
                allocator,
                item,
                evictions,
                prior_node_id=prior["match_node_id"] if prior else None,
                prior_prompt_node_id=prior["prompt_node_id"] if prior else None,
                checkpoint_on_finish=True,
                )
            finally:
                cache.match_prefix = original_cache_match
            if len(observed_match) != 1:
                raise AssertionError(f"expected one instrumented match, saw {len(observed_match)}")
            row["match_end_mru"] = observed_match[0]
            finish_path_after_release = structured_path_snapshot(cache, row["finish_node_id"])
            if row["prefix_len_after_req_init"] != row["joint_prefix_tokens"]:
                raise AssertionError(
                    f"Req prefix length differs from the Rust joint hit at send {item['send_position']}: "
                    f"{row['prefix_len_after_req_init']} != {row['joint_prefix_tokens']}"
                )
            if row["full_hit_tokens"] > row["oracle_tokens"]:
                raise AssertionError(
                    f"Full match exceeds the offline history oracle at send {item['send_position']}: "
                    f"{row['full_hit_tokens']} > {row['oracle_tokens']}"
                )
            if row["joint_prefix_tokens"] > row["oracle_tokens"]:
                raise AssertionError(
                    f"joint match exceeds the offline history oracle at send {item['send_position']}: "
                    f"{row['joint_prefix_tokens']} > {row['oracle_tokens']}"
                )
            if item["send_position"] in FOCUS_SENDS:
                causal_observations.append({
                    "send_position": item["send_position"],
                    "client": item["client"], "round": item["round"],
                    "oracle_tokens": row["oracle_tokens"],
                    "full_hit_tokens": row["full_hit_tokens"],
                    "joint_prefix_tokens": row["joint_prefix_tokens"],
                    "finish_node_id": row.get("finish_node_id"),
                    "finish_path_after_release": finish_path_after_release,
                    "prior_node_before_match": row.get("prior_node_before_match"),
                    "previous_finish_node_state_after_release": (
                        prior.get("finish_node_state_after_release") if prior else None
                    ),
                    "previous_finish_path_after_release": (
                        prior.get("finish_path_after_release") if prior else None
                    ),
                    "prior_finish_path_before_match": prior_finish_path_before_match,
                    "prior_prompt_path_before_match": row.get("prior_prompt_path_before_match"),
                    "prompt_path_after_release": row.get("prompt_path_after_release"),
                    "prompt_state_before_release": row.get("prompt_state_before_release"),
                    "prompt_state_after_release": row.get("prompt_state_after_release"),
                    "evictions_during_request": row.get("evictions_during_request", []),
                })
            state["req"] = None
            request_events = evictions[before_events:]
            row["full_evicted_since_prior"] = sum(e["full_evicted"] for e in request_events)
            row["swa_evicted_since_prior"] = sum(
                sum(e["window_evicted"].values()) for e in request_events
            )
            previous[item["client"]] = {
                "match_node_id": row["finish_node_id"],
                "prompt_node_id": row["prompt_node_id"],
                "finish_node_state_after_release": row.get("finish_node"),
                "prompt_path_after_release": row.get("prompt_path_after_release"),
                "finish_path_after_release": finish_path_after_release,
                "send_position": item["send_position"], "round": item["round"],
            }
            rows.append({
                key: row.get(key)
                for key in (
                    "send_position", "client", "round", "prompt_len", "prompt_sha",
                    "oracle_tokens", "full_hit_tokens", "joint_prefix_tokens",
                    "swa_contiguous_valid_tokens", "first_invalid", "full_evicted_since_prior",
                    "swa_evicted_since_prior", "match_end_mru",
                )
            })
        cache.tree_core.sanity_check([], [])
    finally:
        d.checkpoint_kv_cache = real_checkpoint
        d.retire_window = real_retire
        d.release_kv_cache = real_release
        d.alloc_token_slots = real_alloc_token_slots
        d.Req.init_next_round_input = real_init_next_round
        core.evict_device_next_node = real_evict_step
        cache._evict_device_leaf = real_evict_leaf

    if len(request_conservation) != len(rows):
        raise AssertionError(
            f"release conservation coverage {len(request_conservation)} != requests {len(rows)}"
        )
    if any(not row["lock_released"] or not row["request_kv_released"]
           for row in request_conservation):
        raise AssertionError("a request retained lock or KV ownership after release")

    result = {
        "condition": args.condition,
        "source_baseline": "993aab1ef4857303618badc44f8266fa1b7876f1",
        "mru_mode": args.mru,
        "capacity": {"full": full, "swa": swa},
        "runtime_config": runtime_config,
        "decode_retirement_mode": (
            "production-predecode-cadence"
            if args.scheduler_window_cadence
            else "T007-D-postdecode-every-token"
        ),
        "decode_retirement_interval": scheduler_interval if args.scheduler_window_cadence else 1,
        "window": d.WINDOW,
        "page_size": d.PAGE,
        "chunk": d.CHUNK,
        "requests_replayed": len(rows),
        "send_positions": [row["send_position"] for row in rows],
        "first_failure": next((row for row in rows if row["first_invalid"]), None),
        "requests": [
            {
                key: row.get(key)
                for key in (
                    "send_position", "client", "round", "prompt_len", "oracle_tokens",
                    "full_hit_tokens", "joint_prefix_tokens", "swa_contiguous_valid_tokens",
                    "first_invalid", "prompt_sha", "full_evicted_since_prior",
                "swa_evicted_since_prior", "match_end_mru",
                )
            }
            for row in rows
        ],
        "evictions": [e for e in evictions if e["send_position"] in FOCUS_SENDS],
        "snapshots": stages,
        "victim_diffs": victim_diffs,
        "victim_steps": victim_steps,
        "direct_victim_events": direct_victim_events,
        "causal_observations": causal_observations,
        "request_release_conservation": request_conservation,
        "physical_scenes": physical_scenes,
        "capacity_events": capacity_events,
        "allocator_end": {
            "full_available": allocator.full_available_size(),
            "swa_available": allocator.swa_available_size(),
        },
        "allocator_peak_used": global_peak_used,
    }
    source_path = Path("/data/tmp/T007/T007-D-20261216/cells") / (
        "fixed-52480/fixed-52480.json"
        if args.condition == "E"
        else "continuous-52480/continuous-52480.json"
    )
    source = json.loads(source_path.read_text())
    source_rows = source["requests"][: len(rows)]
    source_validation = []
    for actual, expected in zip(rows, source_rows):
        fields = ("send_position", "client", "round", "prompt_len", "prompt_sha", "oracle_tokens", "full_hit_tokens", "joint_prefix_tokens")
        compare_fields = ("send_position", "client", "round", "prompt_len", "prompt_sha")
        differences = {key: [actual.get(key), expected.get(key)] for key in compare_fields if actual.get(key) != expected.get(key)}
        source_validation.append({"send_position": actual["send_position"], "matches_frozen_T007D": not differences, "differences": differences})
    if not all(row["matches_frozen_T007D"] for row in source_validation):
        raise AssertionError("bounded replay diverges from frozen T007-D request identities")
    result["frozen_T007D_source"] = str(source_path)
    result["frozen_T007D_source_matches"] = sum(row["matches_frozen_T007D"] for row in source_validation)
    result["frozen_T007D_source_validation"] = source_validation
    for victim in victim_diffs:
        send = victim["send_position"]
        suffix = "" if victim["pressure_index"] == 0 else f"_{victim['pressure_index'] + 1}"
        before = next(s for s in stages if s["send_position"] == send and s["stage"] == f"before_evict_for_alloc{suffix}")
        after = next(s for s in stages if s["send_position"] == send and s["stage"] == f"after_evict_for_alloc{suffix}")
        changed_ids = {change["node_id"] for change in victim["changed_nodes"]}
        damaged = {}
        for owner, before_stats in before["window_analysis"]["per_endpoint"].items():
            path_ids = set(before_stats["matched_path_node_ids"])
            if not (path_ids & changed_ids):
                continue
            after_stats = after["window_analysis"]["per_endpoint"].get(owner)
            if after_stats is not None and before_stats["resident_window_tokens"] > after_stats["resident_window_tokens"]:
                damaged[owner] = {
                    "resident_window_tokens_before": before_stats["resident_window_tokens"],
                    "resident_window_tokens_after": after_stats["resident_window_tokens"],
                    "lost_tokens": before_stats["resident_window_tokens"] - after_stats["resident_window_tokens"],
                    "victim_path_nodes": sorted(path_ids & changed_ids),
                }
        victim["damaged_endpoint_windows"] = damaged
    output = args.out / f"{args.condition}-full{full}-send0-{len(rows)-1}.json"
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(output)


if __name__ == "__main__":
    main()
