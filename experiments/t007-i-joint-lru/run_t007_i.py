#!/usr/bin/env python3
"""CPU replay using upstream Unified Memory with native joint_lru."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from array import array
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "test/registered/unit/mem_cache"))
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ.pop("SGLANG_EXPERIMENTAL_SWA_MATCH_END_MRU_SUPPRESSION", None)

import torch

_d_spec = importlib.util.spec_from_file_location(
    "t007_d_driver", ROOT / "experiments/t007-d-equal-budget/run_t007_d.py"
)
d = importlib.util.module_from_spec(_d_spec)
sys.modules[_d_spec.name] = d
_d_spec.loader.exec_module(d)

from sglang.srt.mem_cache.cache_init_params import CacheInitParams
from sglang.srt.mem_cache.kv.alloc.demand import KVDemand
from sglang.srt.mem_cache.kv.build import build_kv_storage
from sglang.srt.mem_cache.kv.decl import MHAGeometry, kv_layer_decls
from sglang.srt.mem_cache.kv.plan import plan_kv_storage
from sglang.srt.mem_cache.kv_cache_configurator import KVCacheConfigurator
from sglang.srt.mem_cache.unified_cache.component_type import ComponentType
from sglang.srt.mem_cache.unified_radix_cache import UnifiedRadixCache
from sglang.srt.runtime_context import get_schedule
from sglang.test.unified_allocator_fixtures import (
    setup_allocator_context,
    storage_parts,
    storage_tree_slots,
)

BYTE_BUDGET = 15_917_293_568
FULL_BPT = 8_192
SWA_BPT = 163_840
PAGE = 1
WINDOW = 1_023
CHUNK = 2_048
CLIENTS = 40
CONTEXT = 32_768
M06_HASHES = d.M06_HASHES
RUN_ROOT = Path("/data/tmp/T007/T007-I-20261216")


def _production_plan():
    config = json.loads(d.MODEL_CONFIG.read_text())
    full_ids = [i for i, kind in enumerate(config["layer_types"]) if kind == "full_attention"]
    swa_ids = [i for i, kind in enumerate(config["layer_types"]) if kind == "sliding_attention"]
    dtype = torch.float8_e5m2
    full_geometry = MHAGeometry(
        head_num=config["num_key_value_heads"],
        head_dim=config["head_dim"],
        v_head_dim=config["v_head_dim"],
        kv_cache_dtype=dtype,
    )
    swa_geometry = MHAGeometry(
        head_num=config["swa_num_key_value_heads"],
        head_dim=config["swa_head_dim"],
        v_head_dim=config["swa_v_head_dim"],
        kv_cache_dtype=dtype,
    )
    decls = kv_layer_decls(
        full_layer_ids=full_ids,
        full_geometry=full_geometry,
        window_layer_ids=swa_ids,
        window_geometry=swa_geometry,
        window=WINDOW,
    )
    plan = plan_kv_storage(decls, page_size=PAGE)
    if plan.owner().spec.entry_bytes() != FULL_BPT:
        raise AssertionError(f"Full geometry is {plan.owner().spec.entry_bytes()} B/token")
    window = plan.primary_window()
    if window is None or window.spec.entry_bytes() != SWA_BPT:
        raise AssertionError(
            f"SWA geometry is {None if window is None else window.spec.entry_bytes()} B/token"
        )
    return config, plan


def build_native_cache(budget_bytes: int = BYTE_BUDGET):
    if torch.cuda.is_available():
        raise RuntimeError("T007-H must run with CUDA hidden")
    setup_allocator_context()
    config, plan = _production_plan()

    # Use the exact upstream production budget adapter over the production plan.
    # The 40-row override is the experiment's concurrent request-table contract.
    cfg = SimpleNamespace(
        _unified_plan=plan,
        _unified_sized=None,
        _unified_window_and_state=lambda: (True, False),
        _unified_request_rows=lambda **kwargs: (0, 0),
        _apply_token_constraints=lambda tokens: tokens,
        model_config=SimpleNamespace(context_len=CONTEXT, sliding_window_size=WINDOW),
        attn_dp_size=1,
        is_draft_worker=False,
    )
    with get_schedule().override(max_running_requests=CLIENTS):
        pool_config = KVCacheConfigurator._unified_config_from_budget(cfg, budget_bytes)
    sized = cfg._unified_sized
    if sized.total_bytes + sized.fixed_bytes != budget_bytes:
        raise AssertionError(
            f"sized arena+fixed={sized.total_bytes + sized.fixed_bytes}, budget={budget_bytes}"
        )
    # Use the production storage constructor with the production sized plan.
    from sglang.srt.mem_cache.kv.build import UnifiedBuildContext

    ctx = UnifiedBuildContext(
        device="cpu",
        start_layer=0,
        end_layer=len(config["layer_types"]),
        enable_memory_saver=False,
        need_sort=False,
        lazy_compaction=True,
        head_num=config["num_key_value_heads"],
        head_dim=config["head_dim"],
        max_num_reqs=CLIENTS,
        model_context_len=CONTEXT,
        req_to_token_headroom=0,
        disable_overlap_schedule=True,
    )
    storage = build_kv_storage(plan, sized, ctx)
    bundle = storage_parts(storage)
    allocator = bundle.token_to_kv_pool_allocator
    # Keep the production storage sub-pool name (window_1023) so the cache maps
    # the tree slot to the native window Band and its shared page mappings.
    slots = storage_tree_slots(storage, window=WINDOW)
    d._register_inspector()
    cache = UnifiedRadixCache(
        CacheInitParams(
            disable=False,
            enable_session_radix_cache=False,
            req_to_token_pool=bundle.req_to_token_pool,
            token_to_kv_pool_allocator=allocator,
            page_size=PAGE,
            sliding_window_size=WINDOW,
            tree_slots=slots,
            eviction_policy="joint_lru",
            tree_core_backend="t007_d_rust_inspector",
        )
    )
    if type(allocator).__name__ != "ChainAllocator":
        raise AssertionError(f"native allocator missing: {type(allocator).__name__}")
    if type(allocator.arena).__name__ != "KVArena":
        raise AssertionError(f"native arena missing: {type(allocator.arena).__name__}")
    if not cache.evicts_by_joint_lru or not cache.tree_core.supports_joint_eviction:
        raise AssertionError(
            "joint_lru configuration did not activate a supporting native TreeCore"
        )
    window_component = next(c for c in cache.components if c != ComponentType.FULL)
    # D/F lifecycle helpers are written against the static SWA component name;
    # route that observation-only name to the production plan's sole SWA slot.
    d.ComponentType = SimpleNamespace(FULL=ComponentType.FULL, SWA=window_component)
    if cache.page_size != PAGE or cache.components[window_component].slot.window != WINDOW:
        raise AssertionError("native cache page/window configuration mismatch")
    retained_windows = dict(cache.window_lengths())
    if WINDOW not in retained_windows.values():
        raise AssertionError(f"native retained window mismatch: {cache.window_lengths()}")
    if allocator.verify_byte_accounting():
        raise AssertionError(allocator.verify_byte_accounting())
    return cache, allocator, {
        "upstream_commit": "168f85b3a1d85935da845cef2dd7fdd777329db1",
        "pool_configurator": "KVCacheConfigurator._unified_config_from_budget",
        "sizing": str(sized),
        "pool_config": str(pool_config),
        "arena_bytes": allocator.arena.total_bytes,
        "fixed_bytes": sized.fixed_bytes,
        "budget_bytes": budget_bytes,
        "budget_reconciles_exactly": allocator.arena.total_bytes + sized.fixed_bytes == budget_bytes,
        "full_entry_bytes": allocator.full_attn_allocator.entry_bytes,
        "swa_entry_bytes": allocator.swa_attn_allocator.entry_bytes,
        "full_target_tokens": sized.full_tokens,
        "swa_target_tokens": sized.window_tokens,
        "full_cap_tokens": sized.full_cap_tokens,
        "window_ratio_target": get_schedule().swa_full_tokens_ratio,
        "max_running_requests": sized.max_running_requests,
        "sink_bytes": plan.sink_bytes(),
        "alignment_bytes": 4096,
        "decode_retirement_interval": 128,
        "decode_retirement_semantics": "production pre-decode interval; last sampled output token has no KV",
        "allocator_class": type(allocator).__name__,
        "arena_class": type(allocator.arena).__name__,
        "cache_class": type(cache).__name__,
        "tree_core_class": type(cache.tree_core).__name__,
        "eviction_policy": "joint_lru",
        "evicts_by_joint_lru": cache.evicts_by_joint_lru,
        "supports_joint_eviction": cache.tree_core.supports_joint_eviction,
        "retained_windows": retained_windows,
        "members": [
            {
                "name": band.sub_pool_name,
                "entry_bytes": band.entry_bytes,
                "virtual_page_capacity": band.num_pages,
                "allocated": band.allocated_count(),
            }
            for band in allocator.members
        ],
        "mru_suppression": os.environ.get("SGLANG_EXPERIMENTAL_SWA_MATCH_END_MRU_SUPPRESSION"),
    }


def run_two_round_oracle(condition: str, budget_bytes: int) -> dict:
    raw, _ = d.build_fixture()
    history = d.prepare_history_fixture(
        raw, continuous_history=condition == "F", checkpoint_on_finish=True
    )
    pair = [next(x for x in history if x["client"] == 0 and x["round"] == r) for r in (0, 1)]
    cache, allocator, runtime = build_native_cache(budget_bytes)
    rows = []
    previous = None
    for item in pair:
        row = run_request_interval128(
            cache,
            allocator,
            item,
            [],
            prior_node_id=None if previous is None else previous["finish_node_id"],
            prior_prompt_node_id=None if previous is None else previous["prompt_node_id"],
            checkpoint_on_finish=True,
        )
        if row["full_hit_tokens"] != row["oracle_tokens"]:
            raise AssertionError(
                f"two-round Full Oracle mismatch {condition} send={item['send_position']}: "
                f"{row['full_hit_tokens']} != {row['oracle_tokens']}"
            )
        if row["joint_prefix_tokens"] != row["oracle_tokens"]:
            raise AssertionError(
                f"two-round joint Oracle mismatch {condition} send={item['send_position']}: "
                f"{row['joint_prefix_tokens']} != {row['oracle_tokens']}"
            )
        errors = allocator.verify_byte_accounting()
        assert_release_guard(
            errors,
            row["lock_returned_after_release"] and row["decode_owned_tokens_after_release"] == 0,
            cache.req_to_token_pool.available_size(),
        )
        rows.append({
            "send_position": item["send_position"],
            "client": item["client"],
            "round": item["round"],
            "prompt_sha": item["prompt_sha"],
            "oracle": row["oracle_tokens"],
            "full_hit": row["full_hit_tokens"],
            "joint_hit": row["joint_prefix_tokens"],
            "swa_contiguous": row["swa_contiguous_valid_tokens"],
            "match_observation": row["match_observation"],
            "released": row["lock_returned_after_release"] and row["decode_owned_tokens_after_release"] == 0,
        })
        previous = row
    return {
        "condition": condition,
        "runtime": runtime,
        "requests": rows,
        "mapping_reconciliation_after_release": _mapping_reconcile(cache, allocator),
    }


def native_shared_capacity_preflight(allocator) -> dict:
    """Ask the real joint allocator about mutually exclusive use of its arena."""
    window = allocator.window_pool_names()[0]
    full_target = allocator.storage.sized.full_tokens
    swa_target = allocator.storage.sized.window_tokens
    full_demand = KVDemand(full_target + 1, {window: 0})
    swa_demand = KVDemand(0, {window: swa_target + 1})
    combined = KVDemand(full_target + 1, {window: swa_target + 1})
    decisions = {
        "full_above_initial_target_admitted_empty_pool": allocator.admits(
            full_demand, empty_pool=True
        ),
        "swa_above_initial_target_admitted_empty_pool": allocator.admits(
            swa_demand, empty_pool=True
        ),
        "both_above_initial_targets_admitted_empty_pool": allocator.admits(
            combined, empty_pool=True
        ),
        "full_target_tokens": full_target,
        "swa_target_tokens": swa_target,
        "full_probe_tokens": full_target + 1,
        "swa_probe_tokens": swa_target + 1,
        "empty_pool_byte_budget": allocator.arena.total_bytes,
    }
    if not decisions["full_above_initial_target_admitted_empty_pool"]:
        raise AssertionError(f"native pool failed to lend unused SWA bytes to Full: {decisions}")
    if not decisions["swa_above_initial_target_admitted_empty_pool"]:
        raise AssertionError(f"native pool failed to lend unused Full bytes to SWA: {decisions}")
    if decisions["both_above_initial_targets_admitted_empty_pool"]:
        raise AssertionError(f"native joint capacity check accepted an over-budget demand: {decisions}")
    return decisions


def _expect_identity_rejection(actual, expected):
    if len(actual) != len(expected) or actual != expected:
        raise AssertionError("request identity mismatch")


def _component_values(core, node, component):
    value = core.get_component_device_value(node, component)
    return [] if value is None else [int(x) for x in value.tolist()]


def _native_residency(cache, allocator):
    core = cache.tree_core
    full = core.component_evictable_size(ComponentType.FULL) + core.component_protected_size(ComponentType.FULL)
    swa_component = d.ComponentType.SWA
    swa = core.component_evictable_size(swa_component) + core.component_protected_size(swa_component)
    bands = {
        band.sub_pool_name: {
            "allocated_units": band.allocated_count(),
            "entry_bytes": band.entry_bytes,
            "live_bytes": band.allocated_count() * band.entry_bytes,
            "physical_page_count": band.num_pages,
            "free_lazy_calls": getattr(band, "_stats_n_free_lazy", None),
            "flush_calls": getattr(band, "_stats_n_flush_calls", None),
            "flush_moves": getattr(band, "_stats_n_flush_moves", None),
            "pages_absorbed": getattr(band, "_stats_n_pages_absorbed", None),
            "device_packs": getattr(band, "_stats_n_device_packs", None),
        }
        for band in allocator.members
    }
    return {
        "tree_full_tokens": full,
        "tree_swa_tokens": swa,
        "bands": bands,
        "resident_kv_bytes": sum(x["live_bytes"] for x in bands.values()),
        "arena_bytes": allocator.arena.total_bytes,
        "fixed_bytes": allocator.storage.sized.fixed_bytes,
        "budget_bytes": allocator.arena.total_bytes + allocator.storage.sized.fixed_bytes,
        "joint_next_token_available_estimate": allocator.available_size(),
        "native_byte_accounting_errors": allocator.verify_byte_accounting(),
    }


def _node_digest(core, node_id):
    if not core.contains_node(node_id):
        return {"node_id": int(node_id), "present": False}
    edge = [int(x) for x in core.get_node_token_ids(node_id)]
    full = _component_values(core, node_id, ComponentType.FULL)
    swa = _component_values(core, node_id, d.ComponentType.SWA)
    return {
        "node_id": int(node_id),
        "present": True,
        "parent": int(core.get_parent_node_id(node_id)),
        "edge_len": len(edge),
        "edge_sha256": hashlib.sha256(",".join(map(str, edge)).encode()).hexdigest()[:16],
        "children": len(core.get_child_node_ids(node_id)),
        "full_value_count": len(full),
        "full_value_sha256": hashlib.sha256(",".join(map(str, full)).encode()).hexdigest()[:16],
        "swa_value_count": len(swa),
        "swa_value_sha256": hashlib.sha256(",".join(map(str, swa)).encode()).hexdigest()[:16],
        "full_lock": core.get_component_device_lock_ref(node_id, ComponentType.FULL),
        "swa_lock": core.get_component_device_lock_ref(node_id, d.ComponentType.SWA),
    }


def _compact_path(path):
    """Drop slot arrays while retaining the Full/SWA ownership evidence."""
    compact = []
    for node in path:
        row = {"node_id": node.get("node_id"), "present": node.get("present", False)}
        for name in ("full", "swa"):
            value = node.get(name)
            row[f"{name}_value_count"] = 0 if value is None else len(value)
            row[f"{name}_value_sha256"] = (
                None
                if value is None
                else hashlib.sha256(",".join(map(str, value)).encode()).hexdigest()[:16]
            )
            row[f"{name}_device_lock"] = node.get(f"{name}_device_lock")
            row[f"{name}_in_lru"] = node.get(f"{name}_in_lru")
            row[f"{name}_lru_rank"] = node.get(f"{name}_lru_rank")
        compact.append(row)
    return compact


def _mapping_reconcile(cache, allocator):
    core = cache.tree_core
    slots = {"full": set(), "swa": set()}
    value_refs = {"full": [], "swa": []}
    for node in core.get_all_node_ids():
        if int(node) == cache.root_node_handle():
            continue
        for name, component in (
            ("full", ComponentType.FULL),
            ("swa", d.ComponentType.SWA),
        ):
            values = _component_values(core, node, component)
            value_refs[name].extend(values)
            slots[name].update(values)
    result = {}
    bands = {band.sub_pool_name: band for band in allocator.members}
    for name, component, band_name in (
        ("full", ComponentType.FULL, "full"),
        ("swa", d.ComponentType.SWA, allocator.swa_attn_allocator.sub_pool_name),
    ):
        band = bands[band_name]
        v2p = band.ids.virtual_to_physical.to(torch.int64)
        p2v = band.ids.physical_to_virtual.to(torch.int64)
        pidx = torch.where(p2v > 0)[0]
        pvirtual = p2v[pidx]
        inverse_ok = bool(torch.equal(v2p[pvirtual], pidx)) if pvirtual.numel() else True
        valid_v = torch.where(v2p > 0)[0]
        vphysical = v2p[valid_v]
        forward_ok = bool(torch.equal(p2v[vphysical], valid_v)) if vphysical.numel() else True
        # Full tree values are owner virtual token ids. SWA tree values are
        # already physical window rows: UnifiedKVStorage.window_ids() performs
        # that translation before publishing them to TreeCore.
        if name == "full":
            physical_values = band.ids.translate(
                torch.tensor(sorted(slots[name]), dtype=torch.int64)
            ) if slots[name] else torch.empty((0,), dtype=torch.int64)
            value_id_space = "owner_virtual_token"
        else:
            physical_values = torch.tensor(
                sorted(slots[name]), dtype=torch.int64
            ) if slots[name] else torch.empty((0,), dtype=torch.int64)
            value_id_space = "window_physical_row"
        mapped_refs = 0
        if value_refs[name]:
            refs = torch.tensor(value_refs[name], dtype=torch.int64)
            if name == "full":
                virtual_units = refs // band.ids.unit_tokens
                in_range = (virtual_units >= 0) & (
                    virtual_units < band.ids.virtual_to_physical.numel() - 1
                )
                mapped_refs = int(
                    (in_range & (band.ids.virtual_to_physical[virtual_units.clamp(
                        min=0, max=band.ids.virtual_to_physical.numel() - 2
                    )] > 0)).sum().item()
                )
            else:
                physical_units = refs // band.page_size
                in_range = (physical_units > 0) & (
                    physical_units < band.ids.physical_to_virtual.numel() - 1
                )
                mapped_refs = int(
                    (in_range & (band.ids.physical_to_virtual[physical_units.clamp(
                        min=0, max=band.ids.physical_to_virtual.numel() - 2
                    )] > 0)).sum().item()
                )
        unique_physical = set(int(x) for x in physical_values.tolist())
        if name == "full":
            mapped_unique_physical = unique_physical - {0}
        else:
            mapped_unique_physical = {
                physical
                for physical in unique_physical
                if 0 < physical < p2v.numel() - 1 and int(p2v[physical]) > 0
            }
        ledger = core.component_evictable_size(component) + core.component_protected_size(component)
        physical_mapping_count = int((p2v > 0).sum().item())
        result[name] = {
            "tree_value_refs": len(value_refs[name]),
            "tree_unique_component_ids": len(slots[name]),
            "tree_value_id_space": value_id_space,
            "tree_unique_physical_ids_including_sink": len(unique_physical),
            "tree_unmapped_or_sink_value_refs": int((physical_values == 0).sum().item()),
            "tree_unique_mapped_physical_ids": len(mapped_unique_physical),
            "tree_unique_unmapped_component_ids": len(
                unique_physical - mapped_unique_physical - {0}
            ),
            "tree_mapped_value_refs": mapped_refs,
            "tree_unmapped_value_refs": len(value_refs[name]) - mapped_refs,
            "tree_value_min": min(value_refs[name]) if value_refs[name] else None,
            "tree_value_max": max(value_refs[name]) if value_refs[name] else None,
            "virtual_to_physical_entries": int(
                (band.ids.virtual_to_physical > 0).sum().item()
            ),
            "physical_to_virtual_entries": physical_mapping_count,
            "band_allocated_count": band.allocated_count(),
            "band_forward_map_count": int(valid_v.numel()),
            "band_reverse_map_count": int(pidx.numel()),
            "ledger_tokens": ledger,
            "ledger_equals_tree_value_refs": ledger == len(value_refs[name]),
            "ledger_equals_allocator_allocated_count": ledger == band.allocated_count(),
            "virtual_to_physical_inverse_ok": inverse_ok,
            "physical_to_virtual_inverse_ok": forward_ok,
            "mapping_count_matches_allocator": (
                physical_mapping_count == band.allocated_count()
            ),
            "physical_map_sha256": hashlib.sha256(p2v.numpy().tobytes()).hexdigest(),
        }
        # Tree values may be repeated across node references, or remain as
        # unmapped tombstones after native eviction. Report those separately;
        # they are not a conservation failure by themselves. Native accounting
        # and each allocator map's own bijection remain independently checked.
    full_physical = set(torch.where(bands["full"].ids.physical_to_virtual > 0)[0].tolist())
    swa_physical = set(
        torch.where(
            bands[allocator.swa_attn_allocator.sub_pool_name].ids.physical_to_virtual > 0
        )[0].tolist()
    )
    if full_physical & swa_physical:
        raise AssertionError("Full and SWA bands overlap physical page IDs")
    return result


def _direct_path_cause(prior_path, intervening_victims, row):
    """Only a path-specific component loss can be causal; pressure alone is UNKNOWN."""
    required_nodes = {int(x["node_id"]) for x in prior_path if x.get("present")}
    needed_component = "full" if row["full_hit_tokens"] < row["oracle_tokens"] else "swa"
    for victim in intervening_victims:
        if victim["node_id"] in required_nodes and needed_component in victim["changed_components"]:
            return {
                "classification": "direct-victim-path",
                "component": needed_component,
                "victim_node_id": victim["node_id"],
            }
    return {"classification": "UNKNOWN", "reason": "no direct demanded-path victim evidence"}


def run_request_interval128(cache, allocator, item, evictions, **kwargs):
    """Match Scheduler's pre-decode retirement cadence with D's Req lifecycle."""
    state = {
        "req": None,
        "prefill_complete": False,
        "peak_band_bytes": {band.sub_pool_name: band.allocated_count() * band.entry_bytes
                             for band in allocator.members},
    }
    state["peak_joint_bytes"] = sum(state["peak_band_bytes"].values())
    state["peak_joint_band_bytes"] = dict(state["peak_band_bytes"])
    real_init = d.Req.init_next_round_input
    real_checkpoint = d.checkpoint_kv_cache
    real_retire = d.retire_window
    real_allocate = d.alloc_token_slots
    real_match = cache.match_prefix
    observed_matches = []

    def init_next_round(req, *args, **call_kwargs):
        state["req"] = req
        return real_init(req, *args, **call_kwargs)

    def checkpoint(req, tree_cache):
        result = real_checkpoint(req, tree_cache)
        if req.extend_end >= len(item["prompt"]):
            state["prefill_complete"] = True
        return result

    def retire_after_decode(req, frontier, tree_cache, **call_kwargs):
        # Production retires before the next decode allocation. Suppress D's
        # post-allocation hook while preserving the same interval=128 call.
        return None

    def allocate(tree_cache, num_tokens):
        req = state["req"]
        if state["prefill_complete"] and req is not None and num_tokens == 1:
            real_retire(
                req,
                len(item["prompt"]) + len(req.output_ids),
                tree_cache,
                eviction_interval=128,
            )
        result = real_allocate(tree_cache, num_tokens)
        for band in allocator.members:
            state["peak_band_bytes"][band.sub_pool_name] = max(
                state["peak_band_bytes"][band.sub_pool_name],
                band.allocated_count() * band.entry_bytes,
            )
        current_band_bytes = {
            band.sub_pool_name: band.allocated_count() * band.entry_bytes
            for band in allocator.members
        }
        current_joint_bytes = sum(current_band_bytes.values())
        if current_joint_bytes > state["peak_joint_bytes"]:
            state["peak_joint_bytes"] = current_joint_bytes
            state["peak_joint_band_bytes"] = current_band_bytes
        return result

    def match(params):
        result = real_match(params)
        query_tokens = len(params.key)
        hit = int(result.device_prefix_len)
        full_hit = int(result.full_kv_hit_length)
        window = cache.components[d.ComponentType.SWA].slot.window
        eligible = hit > 0 and hit == full_hit and query_tokens - hit >= window + PAGE
        suppressed = bool(getattr(result, "swa_match_end_mru_suppressed", False))
        if suppressed:
            raise AssertionError("ordinary-LRU-only MRU suppression must be disabled for joint_lru")
        observed_matches.append({
            "query_key_atoms": query_tokens,
            "joint_hit_tokens": hit,
            "full_hit_tokens": full_hit,
            "window": window,
            "page_size": PAGE,
            "suppression_eligible": eligible,
            "mru_refresh_suppressed": suppressed,
        })
        return result

    d.Req.init_next_round_input = init_next_round
    d.checkpoint_kv_cache = checkpoint
    d.retire_window = retire_after_decode
    d.alloc_token_slots = allocate
    cache.match_prefix = match
    try:
        row = d.run_request(cache, allocator, item, evictions, **kwargs)
        if len(observed_matches) != 1:
            raise AssertionError(f"expected one production match call, got {len(observed_matches)}")
        row["match_observation"] = observed_matches[0]
        row["request_peak_band_bytes"] = dict(state["peak_band_bytes"])
        row["request_peak_kv_bytes"] = state["peak_joint_bytes"]
        row["request_peak_joint_band_bytes"] = dict(state["peak_joint_band_bytes"])
        return row
    finally:
        d.Req.init_next_round_input = real_init
        d.checkpoint_kv_cache = real_checkpoint
        d.retire_window = real_retire
        d.alloc_token_slots = real_allocate
        cache.match_prefix = real_match


def assert_release_guard(ledger_errors, released, request_rows_available):
    if ledger_errors:
        raise AssertionError(f"allocator byte accounting failed: {ledger_errors}")
    if not released or request_rows_available != CLIENTS:
        raise AssertionError(
            f"request resource release failed: released={released}, "
            f"available_rows={request_rows_available}, expected={CLIENTS}"
        )


def preflight_guard_self_checks():
    expected = [(0, 0, 0, "a"), (1, 0, 1, "b")]
    for bad in (expected[:1], [(0, 0, 0, "a"), (1, 1, 1, "b")]):
        try:
            _expect_identity_rejection(bad, expected)
        except AssertionError:
            continue
        raise AssertionError("identity guard accepted missing or changed records")
    try:
        assert_release_guard(["synthetic accounting mismatch"], True, CLIENTS)
    except AssertionError:
        pass
    else:
        raise AssertionError("release guard accepted a corrupted allocator ledger")
    try:
        assert_release_guard([], False, CLIENTS - 1)
    except AssertionError:
        pass
    else:
        raise AssertionError("release guard accepted request ownership leakage")
    # Prior pressure without a victim/path intersection must stay UNKNOWN.
    pressure_only = _direct_path_cause(
        [{"node_id": 17, "present": True}], [],
        {"full_hit_tokens": 0, "oracle_tokens": 10},
    )
    if pressure_only["classification"] != "UNKNOWN":
        raise AssertionError("causal guard inferred cause from capacity pressure alone")
    return {"missing_identity_rejected": True, "changed_identity_rejected": True,
            "pressure_without_victim_is_unknown": pressure_only["classification"] == "UNKNOWN"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--condition", choices=("E", "F"), required=True)
    parser.add_argument("--limit", type=int, default=800)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--preflight-budget", type=int)
    args = parser.parse_args()
    if args.preflight_budget is not None:
        guards = preflight_guard_self_checks()
        cache, allocator, runtime = build_native_cache(args.preflight_budget)
        sharing = native_shared_capacity_preflight(allocator)
        two_round = {
            condition: run_two_round_oracle(condition, args.preflight_budget)
            for condition in ("E", "F")
        }
        print(json.dumps({
            "native_build_preflight": runtime,
            "joint_available_tokens_observer": allocator.available_size(),
            "accounting_errors": allocator.verify_byte_accounting(),
            "guard_self_checks": guards,
            "native_shared_capacity_decisions": sharing,
            "two_round_oracle": two_round,
        }, indent=2))
        return
    out = args.out or (RUN_ROOT / args.condition)
    out.mkdir(parents=True, exist_ok=True)
    raw_fixture, order = d.build_fixture()
    fixture = d.prepare_history_fixture(
        raw_fixture,
        continuous_history=args.condition == "F",
        checkpoint_on_finish=True,
    )
    if args.limit != 800:
        fixture = fixture[: args.limit]
    if len(fixture) != args.limit:
        raise AssertionError(f"fixture count {len(fixture)} != requested {args.limit}")
    cache, allocator, runtime = build_native_cache()
    binary = Path(cache.tree_core._bindings.__file__).resolve()
    runtime["rust_binary"] = str(binary)
    runtime["rust_binary_sha256"] = hashlib.sha256(binary.read_bytes()).hexdigest()
    runtime["fixture_order_records"] = len(order)
    runtime["fixture_records"] = len(fixture)
    runtime["fixture_condition"] = args.condition

    # Compare request identity to the frozen D cell with exact cardinality and
    # indexed keys; no zip truncation can hide omissions or reordered records.
    frozen_path = Path("/data/tmp/T007/T007-D-20261216/cells") / (
        "fixed-52480/fixed-52480.json"
        if args.condition == "E"
        else "continuous-52480/continuous-52480.json"
    )
    frozen = json.loads(frozen_path.read_text())["requests"]
    if len(frozen) != 800 or len(fixture) != 800:
        raise AssertionError(f"expected 800 frozen and candidate fixture rows: {len(frozen)}, {len(fixture)}")
    expected = [
        (row["send_position"], row["client"], row["round"], row["prompt_sha"])
        for row in frozen
    ]
    actual = [
        (row["send_position"], row["client"], row["round"], row["prompt_sha"])
        for row in fixture
    ]
    _expect_identity_rejection(actual, expected)

    events = []
    victim_events = []
    state = {"item": None}
    original_reclaim = cache.reclaim_jointly
    original_leaf_evict = cache._evict_device_leaf
    core = cache.tree_core
    original_evict_step = core.evict_device_next_node
    swa_cursor = {"node": None}

    def tracked_leaf_evict(node_id, tracker):
        before = _node_digest(cache.tree_core, node_id)
        tracker_before = {str(k): int(v) for k, v in tracker.items()}
        backup = original_leaf_evict(node_id, tracker)
        after = _node_digest(cache.tree_core, node_id)
        changed = []
        for name in ("full", "swa"):
            if before.get(f"{name}_value_sha256") != after.get(f"{name}_value_sha256"):
                changed.append(name)
        victim_events.append({
            "send_position": None if state["item"] is None else state["item"]["send_position"],
            "client": None if state["item"] is None else state["item"]["client"],
            "node_id": int(node_id),
            "before": before,
            "after": after,
            "changed_components": changed,
            "tracker_delta": {
                key: int(value) - tracker_before.get(key, 0)
                for key, value in {str(k): int(v) for k, v in tracker.items()}.items()
            },
            "backup_kv_returned": backup is not None,
            "tracker_after": {str(k): int(v) for k, v in tracker.items()},
        })
        return backup

    cache._evict_device_leaf = tracked_leaf_evict

    def tracked_evict_step(component, tracker):
        lru = [int(node) for node in core.get_component_device_lru_node_ids(component)]
        ranks = {node: rank for rank, node in enumerate(lru)}
        name = "full" if component == ComponentType.FULL else "swa"
        selected_index = len(lru) - 1
        if name == "swa":
            cursor = swa_cursor["node"]
            selected_index = ranks.get(cursor, len(lru)) - 1
        while selected_index >= 0:
            node = lru[selected_index]
            if core.get_component_device_lock_ref(node, component) == 0:
                break
            selected_index -= 1
        selected = lru[selected_index] if selected_index >= 0 else None
        before = _node_digest(core, selected) if selected is not None else None
        tracker_before = {str(k): int(v) for k, v in tracker.items()}
        result = original_evict_step(component, tracker)
        after = _node_digest(core, selected) if selected is not None else None
        if name == "swa":
            swa_cursor["node"] = lru[selected_index - 1] if selected_index > 0 else None
        changed = []
        if before is not None and after is not None:
            for comp in ("full", "swa"):
                if before.get(f"{comp}_value_sha256") != after.get(f"{comp}_value_sha256"):
                    changed.append(comp)
        delta = {
            str(k): int(v) - tracker_before.get(str(k), 0)
            for k, v in tracker.items()
        }
        if changed or (result.node_id is None and result.made_progress):
            victim_events.append({
                "send_position": None if state["item"] is None else state["item"]["send_position"],
                "client": None if state["item"] is None else state["item"]["client"],
                "event_kind": "internal-tombstone-or-tree-step",
                "component": name,
                "node_id": None if selected is None else int(selected),
                "step_returned_node_id": None if result.node_id is None else int(result.node_id),
                "made_progress": bool(result.made_progress),
                "changed_components": changed,
                "tracker_delta": delta,
                "before": before,
                "after": after,
            })
        return result

    core.evict_device_next_node = tracked_evict_step

    def reclaim(demand, **kwargs):
        before = {
            "send_position": None if state["item"] is None else state["item"]["send_position"],
            "demand": {"full_tokens": demand.full_tokens, "window_tokens": dict(demand.window_tokens)},
            "reclaim_kwargs": kwargs,
            "fits_before": allocator.ensure_capacity(demand),
            "admitted_if_empty": allocator.admits(demand, empty_pool=True),
            "arena_bytes": allocator.arena.total_bytes,
            "allocated_before": {b.sub_pool_name: b.allocated_count() for b in allocator.members},
            "full_available_estimate_before": allocator.full_available_size(),
            "swa_available_estimate_before": allocator.swa_available_size(),
        }
        result = original_reclaim(demand, **kwargs)
        before.update({
            "fits_after": allocator.ensure_capacity(demand),
            "reclaim_result": repr(result),
            "allocated_after": {b.sub_pool_name: b.allocated_count() for b in allocator.members},
            "full_available_estimate_after": allocator.full_available_size(),
            "swa_available_estimate_after": allocator.swa_available_size(),
            "full_reclaimed_units": max(
                0,
                before["allocated_before"][allocator.full_attn_allocator.sub_pool_name]
                - allocator.full_attn_allocator.allocated_count(),
            ),
            "swa_reclaimed_units": max(
                0,
                before["allocated_before"][allocator.swa_attn_allocator.sub_pool_name]
                - allocator.swa_attn_allocator.allocated_count(),
            ),
            "accounting_errors": allocator.verify_byte_accounting(),
        })
        events.append(before)
        return result

    cache.reclaim_jointly = reclaim
    rows = []
    previous = {}
    initial_residency = _native_residency(cache, allocator)
    for item in fixture:
        state["item"] = item
        prior = previous.get(item["client"])
        victim_event_start = len(victim_events)
        reclaim_event_start = len(events)
        prior_path_at_release = (
            prior["finish_path_after_release"]
            if prior else []
        )
        prior_path_before_match = (
            d.path_snapshot(cache, prior["finish_node_id"])
            if prior and prior["finish_node_id"] is not None
            else []
        )
        intervening_victims = (
            victim_events[prior["victim_event_count"]:victim_event_start]
            if prior else []
        )
        row = run_request_interval128(
            cache,
            allocator,
            item,
            [],
            prior_node_id=prior["match_node_id"] if prior else None,
            prior_prompt_node_id=prior["prompt_node_id"] if prior else None,
            checkpoint_on_finish=True,
        )
        if row["prefix_len_after_req_init"] != row["joint_prefix_tokens"]:
            raise AssertionError(f"Req/Rust joint prefix mismatch send={item['send_position']}")
        if row["full_hit_tokens"] > row["oracle_tokens"] or row["joint_prefix_tokens"] > row["oracle_tokens"]:
            raise AssertionError(f"cache hit exceeds Oracle send={item['send_position']}")
        assert_release_guard(
            allocator.verify_byte_accounting(),
            row["lock_returned_after_release"] is True
            and row["decode_owned_tokens_after_release"] == 0,
            cache.req_to_token_pool.available_size(),
        )
        row["oracle_fraction"] = row["joint_prefix_tokens"] / max(1, row["oracle_tokens"])
        row["joint_input_fraction"] = row["joint_prefix_tokens"] / max(1, row["prompt_len"])
        miss_cause = _direct_path_cause(
            prior_path_at_release,
            intervening_victims,
            row,
        ) if row["joint_prefix_tokens"] < row["oracle_tokens"] else None
        if miss_cause is not None:
            required_path_ids = {
                int(node["node_id"])
                for node in prior_path_at_release
                if node.get("present")
            }
            row["direct_causal_context"] = {
                "prior_request": None
                if prior is None
                else {
                    "send_position": prior["send_position"],
                    "round": prior["round"],
                },
                "prior_finish_path_after_release": _compact_path(prior_path_at_release),
                "victims_on_prior_path_before_current_match": [
                    event
                    for event in intervening_victims
                    if event.get("node_id") in required_path_ids
                ],
            }
        residency = _native_residency(cache, allocator)
        if residency["budget_bytes"] > BYTE_BUDGET:
            raise AssertionError("runtime arena plus fixed allocations exceeded the frozen byte budget")
        previous[item["client"]] = {
            "send_position": item["send_position"],
            "round": item["round"],
            "match_node_id": row["finish_node_id"],
            "finish_node_id": row["finish_node_id"],
            "prompt_node_id": row["prompt_node_id"],
            "finish_path_after_release": d.path_snapshot(cache, row["finish_node_id"]),
            "victim_event_count": len(victim_events),
        }
        rows.append({
            key: row.get(key)
            for key in (
                "send_position", "client", "round", "prompt_len", "prompt_sha",
                "oracle_tokens", "oracle_same_client_tokens", "oracle_cross_client_tokens",
                "full_hit_tokens", "joint_prefix_tokens", "oracle_fraction", "joint_input_fraction",
                "full_evicted_since_prior", "swa_evicted_since_prior",
                "decode_owned_tokens_after_release", "lock_returned_after_release",
                "direct_causal_context",
            )
        })
        rows[-1]["resident_full_tree_tokens"] = residency["tree_full_tokens"]
        rows[-1]["resident_swa_tree_tokens"] = residency["tree_swa_tokens"]
        rows[-1]["resident_full_bytes"] = residency["bands"]["full"]["live_bytes"]
        rows[-1]["resident_swa_bytes"] = residency["bands"][allocator.swa_attn_allocator.sub_pool_name]["live_bytes"]
        rows[-1]["resident_kv_bytes"] = residency["resident_kv_bytes"]
        rows[-1]["request_peak_band_bytes"] = row["request_peak_band_bytes"]
        rows[-1]["request_peak_joint_band_bytes"] = row["request_peak_joint_band_bytes"]
        rows[-1]["request_peak_kv_bytes"] = row["request_peak_kv_bytes"]
        if row["request_peak_kv_bytes"] > allocator.arena.total_bytes:
            raise AssertionError(
                f"joint allocated KV bytes exceed KVArena at send {item['send_position']}: "
                f"{row['request_peak_kv_bytes']} > {allocator.arena.total_bytes}"
            )
        rows[-1]["joint_next_token_available_estimate"] = residency["joint_next_token_available_estimate"]
        rows[-1]["miss_cause"] = miss_cause
        rows[-1]["match_observation"] = row["match_observation"]
        request_reclaims = events[reclaim_event_start:]
        rows[-1]["native_full_reclaimed_units"] = sum(
            event["full_reclaimed_units"] for event in request_reclaims
        )
        rows[-1]["native_swa_reclaimed_units"] = sum(
            event["swa_reclaimed_units"] for event in request_reclaims
        )
        rows[-1]["victim_event_count"] = len(victim_events) - victim_event_start
        if item["send_position"] == 0 or row["first_invalid"]:
            rows[-1]["mapping_reconciliation"] = _mapping_reconcile(cache, allocator)
    cache.tree_core.sanity_check([], [])
    core.evict_device_next_node = original_evict_step
    cache._evict_device_leaf = original_leaf_evict
    cache.reclaim_jointly = original_reclaim
    if len(rows) != 800:
        raise AssertionError(f"incomplete requests: {len(rows)}/800")
    result = {
        "condition": args.condition,
        "request_count": len(rows),
        "runtime": runtime,
        "rounds": [
            {
                "round": round_id,
                "requests": sum(row["round"] == round_id for row in rows),
                "oracle": sum(row["oracle_tokens"] for row in rows if row["round"] == round_id),
                "full_hit": sum(row["full_hit_tokens"] for row in rows if row["round"] == round_id),
                "joint_hit": sum(row["joint_prefix_tokens"] for row in rows if row["round"] == round_id),
                "joint_oracle": sum(row["joint_prefix_tokens"] for row in rows if row["round"] == round_id) / max(1, sum(row["oracle_tokens"] for row in rows if row["round"] == round_id)),
                "joint_input": sum(row["joint_prefix_tokens"] for row in rows if row["round"] == round_id) / max(1, sum(row["prompt_len"] for row in rows if row["round"] == round_id)),
                "full_resident_peak_bytes": max((row["resident_full_bytes"] for row in rows if row["round"] == round_id), default=0),
                "swa_resident_peak_bytes": max((row["resident_swa_bytes"] for row in rows if row["round"] == round_id), default=0),
                "joint_resident_peak_bytes": max((row["resident_kv_bytes"] for row in rows if row["round"] == round_id), default=0),
                "joint_request_peak_bytes": max((row["request_peak_kv_bytes"] for row in rows if row["round"] == round_id), default=0),
            }
            for round_id in range(20)
        ],
        "summary": {
            "oracle_tokens": sum(row["oracle_tokens"] for row in rows),
            "full_hit_tokens": sum(row["full_hit_tokens"] for row in rows),
            "joint_hit_tokens": sum(row["joint_prefix_tokens"] for row in rows),
            "joint_oracle": sum(row["joint_prefix_tokens"] for row in rows) / max(1, sum(row["oracle_tokens"] for row in rows)),
            "joint_input": sum(row["joint_prefix_tokens"] for row in rows) / max(1, sum(row["prompt_len"] for row in rows)),
            "first_joint_miss": next((row for row in rows if row["joint_prefix_tokens"] < row["oracle_tokens"]), None),
            "first_full_miss": next((row for row in rows if row["full_hit_tokens"] < row["oracle_tokens"]), None),
        },
        "requests": rows,
        "native_reclaims": events,
        "native_leaf_victims": victim_events,
        "peak_native_resident": {
            "full_bytes": max((row["resident_full_bytes"] for row in rows), default=0),
            "swa_bytes": max((row["resident_swa_bytes"] for row in rows), default=0),
            "joint_bytes": max((row["resident_kv_bytes"] for row in rows), default=0),
            "request_peak_kv_bytes": max((row["request_peak_kv_bytes"] for row in rows), default=0),
        },
        "native_allocator_stats_start": initial_residency["bands"],
        "native_allocator_stats_end": _native_residency(cache, allocator)["bands"],
        "allocator_accounting_errors_final": allocator.verify_byte_accounting(),
    }
    result_path = out / f"{args.condition}-unified-memory.json"
    result_path.write_text(json.dumps(result, indent=2) + "\n")
    (out / "runtime.json").write_text(json.dumps(runtime, indent=2) + "\n")
    print(json.dumps({"result": str(result_path), "summary": result["summary"], "runtime": runtime}, indent=2))


if __name__ == "__main__":
    main()
