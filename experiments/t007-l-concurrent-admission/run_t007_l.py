#!/usr/bin/env python3
"""CPU-only native admission/lifecycle pressure using the frozen T007-K cache."""

from __future__ import annotations

import argparse
import importlib.util
import json
import pickle
import sys
from types import SimpleNamespace
from collections import Counter
from array import array
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_ROOT = Path("/data/tmp/T007/T007-L-20261217")
K_PATH = ROOT / "experiments/t007-j-endpoint-protection/run_t007_j.py"
FIXTURE_ROOT = Path("/data/tmp/T007/T007-J-20261217/fixtures")
MAX_RUNNING = 32
CHUNK = 2048
RETIREMENT_INTERVAL = 128
EXPECTED_LAST_ROUND = {"E": 962_560, "F": 972_760}
EXPECTED_PRIOR = {"E": 8_570_887, "F": 8_754_487}


class CapacitySummary:
    """Bounded observer for native reclaim calls; retain only pressure evidence."""

    def __init__(self):
        self.calls = 0
        self.fits_before_false = 0
        self.fits_after_false = 0
        self.fallbacks = 0
        self.full_reclaimed = 0
        self.swa_reclaimed = 0
        self.max_demand_bytes = 0
        self.max_resident_before = 0
        self.max_resident_after = 0
        self.max_resident_plus_demand = 0
        self.pressure_event_count = 0
        self.pressure_events = []

    def append(self, event):
        self.calls += 1
        self.fits_before_false += int(not event["fits_before"])
        self.fits_after_false += int(not event["fits_after"])
        self.fallbacks += int(event["ordinary_component_fallback"])
        self.full_reclaimed += int(event["full_reclaimed_tokens"])
        self.swa_reclaimed += sum(int(v) for v in event["window_reclaimed_tokens"].values())
        self.max_demand_bytes = max(self.max_demand_bytes, int(event["joint_demand_bytes"]))
        self.max_resident_before = max(
            self.max_resident_before, int(event["resident_before"]["resident_kv_bytes"])
        )
        self.max_resident_after = max(
            self.max_resident_after, int(event["resident_after"]["resident_kv_bytes"])
        )
        self.max_resident_plus_demand = max(
            self.max_resident_plus_demand,
            int(event["resident_after"]["resident_kv_bytes"])
            + int(event["joint_demand_bytes"]),
        )
        if (
            not event["fits_before"]
            or not event["fits_after"]
            or event["full_reclaimed_tokens"]
            or any(event["window_reclaimed_tokens"].values())
        ):
            self.pressure_event_count += 1
            if len(self.pressure_events) < 64:
                self.pressure_events.append({
                    key: event[key]
                    for key in (
                        "path", "demand", "joint_demand_bytes", "fits_before", "fits_after",
                        "full_reclaimed_tokens", "window_reclaimed_tokens",
                        "reclaimed_bytes_by_pool", "resident_before", "resident_after",
                        "protected_before", "protected_after", "ordinary_component_fallback",
                    )
                })

    def __len__(self):
        # D's production request lifecycle stores the number of reclaim calls
        # at its end; it does not slice or inspect this observer.
        return self.calls

    def summary(self):
        return {
            "allocation_calls": self.calls,
            "fits_before_false": self.fits_before_false,
            "fits_after_false": self.fits_after_false,
            "ordinary_component_fallbacks": self.fallbacks,
            "full_reclaimed_tokens": self.full_reclaimed,
            "swa_reclaimed_tokens": self.swa_reclaimed,
            "max_joint_demand_bytes": self.max_demand_bytes,
            "max_resident_before_reclaim_bytes": self.max_resident_before,
            "max_resident_after_reclaim_bytes": self.max_resident_after,
            "max_post_reclaim_plus_demand_bytes": self.max_resident_plus_demand,
            "retained_pressure_event_count": len(self.pressure_events),
            "total_pressure_event_count": self.pressure_event_count,
            "pressure_events": self.pressure_events,
        }


class CellFailure(RuntimeError):
    def __init__(self, message: str, evidence: dict):
        super().__init__(message)
        self.evidence = evidence


def observe_resident(peak: dict, allocator):
    resident = K._pool_residency(allocator)
    peak["resident_kv_bytes"] = max(peak.get("resident_kv_bytes", 0), resident["resident_kv_bytes"])
    for name, band in resident["bands"].items():
        peak.setdefault("bands", {}).setdefault(name, {})["allocated_units"] = max(
            peak.get("bands", {}).get(name, {}).get("allocated_units", 0), band["allocated_units"]
        )
    return resident


def observe_request_peak(peak: dict, row: dict, allocator):
    if "request_peak_band_bytes" not in row:
        raise AssertionError("frozen lifecycle omitted measured per-request allocation peak")
    bands = {band.sub_pool_name: band for band in allocator.members}
    for name, live_bytes in row["request_peak_band_bytes"].items():
        band = bands[name]
        entry_bytes = int(band.entry_bytes)
        units = int(live_bytes) // entry_bytes
        snapshot = peak.setdefault("bands", {}).setdefault(name, {})
        snapshot["allocated_units"] = max(snapshot.get("allocated_units", 0), units)
        snapshot["live_bytes"] = max(snapshot.get("live_bytes", 0), int(live_bytes))
    peak["resident_kv_bytes"] = max(
        peak.get("resident_kv_bytes", 0), int(row["request_peak_kv_bytes"])
    )


def load_k():
    spec = importlib.util.spec_from_file_location("t007_k_for_l", K_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load frozen K runner {K_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


K = load_k()
D = K.d
I = K.i
import torch
from sglang.srt.managers.schedule_batch import Req, ScheduleBatch
from sglang.srt.managers.schedule_policy import AddReqResult, PrefillAdder
from sglang.srt.managers.scheduler_components.request_retirer import RequestRetirer
from sglang.srt.sampling.sampling_batch_info import SamplingBatchInfo
from sglang.srt.sampling.penaltylib.orchestrator import BatchedPenalizerOrchestrator
from sglang.srt.mem_cache.allocation import alloc_token_slots, retire_window
from sglang.srt.mem_cache.common import checkpoint_kv_cache, release_kv_cache
from sglang.srt.mem_cache.prefill_budget import ChainPrefillBudget
from sglang.srt.speculative.spec_info import SpeculativeAlgorithm


def read_fixture(condition: str) -> tuple[list[dict], list[dict]]:
    path = FIXTURE_ROOT / f"{condition}-short.pkl"
    with path.open("rb") as stream:
        payload = pickle.load(stream)
    if payload.get("condition") != condition or payload.get("fixture_requests_verified") != 800:
        raise AssertionError(f"unexpected frozen fixture manifest: {path}")
    fixture, order = payload["fixture"], payload["m06_order"]
    if len(fixture) != 800 or len(order) != 800:
        raise AssertionError(f"frozen fixture/order is incomplete: {len(fixture)}/{len(order)}")
    K._fixture_identity_check(fixture, order)
    return fixture, order


def build(condition: str):
    K.ARENA_TMPDIR = OUT_ROOT / condition / "arena"
    cache, allocator, runtime = K.build_native_cache()
    if not runtime["supports_joint_eviction"] or not runtime["evicts_by_joint_lru"]:
        raise AssertionError("native joint_lru is not active")
    if runtime["arena_bytes"] != 15_911_919_616 or runtime["sink_bytes"] != 163_840:
        raise AssertionError(f"K native arena/sink differs from contract: {runtime}")
    return cache, allocator, runtime


def _new_req(item: dict, *, rid: str | None = None):
    return Req(
        rid=rid or f"t007-l-c{item['client']:02d}-r{item['round']:02d}",
        origin_input_text="",
        origin_input_ids=array("q", item["prompt"]),
        sampling_params=D.SamplingParams(
            temperature=0, max_new_tokens=len(item["output"])
        ),
    )


def _match_once(cache, req: Req) -> dict:
    matches = []
    original = cache.match_prefix

    def capture(params):
        result = original(params)
        matches.append(result)
        return result

    cache.match_prefix = capture
    try:
        req.init_next_round_input(cache, cow_mamba=False, defer_cow_slot=True)
    finally:
        cache.match_prefix = original
    if len(matches) != 1:
        raise AssertionError(f"one business match expected, got {len(matches)}")
    result = matches[0]
    return {
        "full": int(result.full_kv_hit_length),
        "joint": int(result.device_prefix_len),
        "matched_node": int(req.last_node),
        "prefix_len": int(req.prefix_len),
        "best_match_node": int(result.best_match_node),
    }


def _running_batch(cache, allocator, reqs):
    batch = ScheduleBatch(
        reqs=list(reqs),
        req_to_token_pool=cache.req_to_token_pool,
        token_to_kv_pool_allocator=allocator,
        tree_cache=cache,
        device="cpu",
        spec_algorithm=SpeculativeAlgorithm.NONE,
    )
    # RequestRetirer.retract_decode uses ScheduleBatch.filter_batch after the
    # native retraction. Supply the same CPU-side row/length tensors Scheduler
    # would have prepared; model forward tensors remain intentionally absent.
    row_ids = [int(req.kv.req_pool_idx) for req in reqs]
    seq_lens = [int(req.extend_end) for req in reqs]
    batch.model_config = SimpleNamespace(is_encoder_decoder=False)
    batch.req_pool_indices = torch.tensor(row_ids, dtype=torch.int64)
    batch.req_pool_indices_cpu = torch.tensor(row_ids, dtype=torch.int64)
    batch.seq_lens = torch.tensor(seq_lens, dtype=torch.int64)
    batch.seq_lens_cpu = torch.tensor(seq_lens, dtype=torch.int64)
    batch.orig_seq_lens = torch.tensor(
        [max(length, len(req.origin_input_ids)) for req, length in zip(reqs, seq_lens)],
        dtype=torch.int32,
    )
    batch.seq_lens_sum = sum(seq_lens)
    # filter_batch is part of the real RequestRetirer path. Sampling has no
    # model forward in this CPU harness, but provide its native empty-penalty
    # state so filtering the surviving rows keeps Scheduler semantics.
    batch.sampling_info = SamplingBatchInfo(
        temperatures=torch.ones(len(reqs), dtype=torch.float32),
        top_ps=torch.ones(len(reqs), dtype=torch.float32),
        top_ks=torch.tensor(
            [req.sampling_params.top_k for req in reqs], dtype=torch.int64
        ),
        min_ps=torch.zeros(len(reqs), dtype=torch.float32),
        is_all_greedy=all(req.sampling_params.top_k == 1 for req in reqs),
        is_any_greedy=any(req.sampling_params.top_k == 1 for req in reqs),
        need_top_p_sampling=False,
        need_top_k_sampling=False,
        need_min_p_sampling=False,
        vocab_size=1,
        device="cpu",
    )
    batch.sampling_info.penalizer_orchestrator = BatchedPenalizerOrchestrator(
        vocab_size=1, batch=batch, penalizers=set()
    )
    return batch


def _request_retirer(cache):
    # Native release/retract logic is retained; only Scheduler output/beam
    # collaborators are inert because this CPU harness has no client stream.
    return RequestRetirer(
        tree_cache=cache,
        beam_coordinator=None,
        hisparse_coordinator=None,
        uocr_runtime=None,
        send_abort_output=lambda *args, **kwargs: None,
        stream_output=lambda *args, **kwargs: None,
    )


def _adder(cache, allocator, running, request_retirer):
    return PrefillAdder(
        page_size=cache.page_size,
        tree_cache=cache,
        token_to_kv_pool_allocator=allocator,
        running_batch=running,
        new_token_ratio=1.0,
        rem_input_tokens=CHUNK,
        rem_chunk_tokens=CHUNK,
        num_mixed_decode_tokens=0,
        max_running_requests=MAX_RUNNING,
        prefill_max_requests=None,
        request_retirer=request_retirer,
    )


def _apply_prefill_chunk(cache, req: Req, *, first: bool) -> dict:
    if first:
        if not req.kv.holds_kv or req.kv.kv_allocated_len != 0:
            raise AssertionError("first admitted chunk must have a fresh, already acquired request row")
        prefix = int(req.prefix_len)
        prefix_ids = cache.prefix_device_indices(req)
        if len(prefix_ids) != prefix:
            raise AssertionError(f"prefix index length {len(prefix_ids)} != {prefix}")
        if prefix:
            cache.req_to_token_pool.write(
                (req.kv.req_pool_idx, slice(0, prefix)), prefix_ids.to(torch.int32)
            )
        req.kv.set_row_len(prefix)
    elif not req.kv.holds_kv:
        raise AssertionError("chunk continuation lost its request row")
    start, end = int(req.prefix_len), int(req.extend_end)
    if end <= start:
        raise AssertionError(f"PrefillAdder admitted empty chunk for {req.rid}: {start}..{end}")
    slots = alloc_token_slots(cache, end - start)
    cache.req_to_token_pool.write(
        (req.kv.req_pool_idx, slice(start, end)), slots.to(torch.int32)
    )
    req.kv.allocate_prealloc(end)
    req.kv.commit_prealloc(end)
    req.full_untruncated_fill_ids = array("q", req.origin_input_ids) + req.output_ids
    checkpoint_kv_cache(req, cache)
    if req.prefix_len != end:
        raise AssertionError(f"checkpoint did not commit chunk end for {req.rid}")
    return {"start": start, "end": end, "tokens": end - start, "complete": end >= len(req.full_untruncated_fill_ids)}


def _finish_req(cache, manager, item, req, match, endpoint_rows):
    prompt_node = int(req.last_node)
    output = item["output"]
    req.output_ids.append(output[-1])  # final sampled token has no KV forward
    req.full_untruncated_fill_ids = array("q", item["prompt"]) + req.output_ids
    req.finished_reason = D.FINISH_LENGTH(1)
    req.finished_len = len(output)
    req.finished_output = True
    release_kv_cache(req, cache, checkpoint=True)
    if req.lock is not None or req.kv.holds_kv:
        raise AssertionError(f"request release leaked lock/row: {req.rid}")
    row = {
        "oracle_tokens": int(item["oracle_tokens"]),
        "full_hit_tokens": int(match["full"]),
        "joint_prefix_tokens": int(match["joint"]),
        "match_node": {"node_id": int(match["matched_node"])},
        "prompt_node_id": prompt_node,
        "finish_node_id": int(req.last_node),
    }
    event = manager.after_request(item, row, compact=True)
    endpoint_rows.append({
        "send_position": item.get("send_position"),
        "client": item.get("client"),
        "round": item.get("round"),
        "oracle": row["oracle_tokens"],
        "full": row["full_hit_tokens"],
        "joint": row["joint_prefix_tokens"],
        "decision": event["decision"],
    })
    return event


def _decode_one(cache, req, state):
    item = state["item"]
    frontier = len(item["prompt"]) + len(req.output_ids)
    retire_window(req, frontier, cache, eviction_interval=RETIREMENT_INTERVAL)
    loc = alloc_token_slots(cache, 1)
    pos = len(item["prompt"]) + len(req.output_ids)
    cache.req_to_token_pool.write(
        (req.kv.req_pool_idx, pos), loc[0].to(torch.int32)
    )
    req.kv.allocate_decode(1)
    req.output_ids.append(item["output"][len(req.output_ids)])
    req.full_untruncated_fill_ids = array("q", item["prompt"]) + req.output_ids
    req.extend_end = pos + 1
    state["decode_forwarded"] += 1


def _run_schedule(
    cache, allocator, manager, items, *, label: str, expected: dict | None,
    capture_state: dict, resident_peak: dict, capacity_events, victim_events, sink_bytes: int,
):
    """Use native PrefillAdder each pass; only the model forward is replaced by KV commits."""
    waiting = deque(items)
    req_items: dict[Req, dict] = {}
    req_matches: dict[Req, dict] = {}
    first_matches: dict[Req, dict] = {}
    req_decode: dict[Req, dict] = {}
    active: list[Req] = []
    chunked_req = None
    request_retirer = _request_retirer(cache)
    endpoint_rows: list[dict] = []
    admits, defers, chunks, decode_batches = [], [], [], []
    prefill_batch_sizes = []
    progress_cycles = 0
    max_active = 0
    max_batch = 0
    overlap_prefill_decode = 0
    per_req_attempts: dict[str, int] = {}
    prefill_budget_passes = Counter()
    prefill_budget_questions = 0
    prefill_budget_demands = 0
    peak_pending_request_rows = 0
    peak_pending_state_slots = 0
    prefill_retractions = 0
    decode_retracted_requests = 0
    decode_capacity_failures = []
    retraction_attempts = 0
    aborted_retractions = []

    def match_and_record(req, item):
        req.full_untruncated_fill_ids = array("q", item["prompt"]) + req.output_ids
        matched = _match_once(cache, req)
        key = req.rid
        per_req_attempts[key] = per_req_attempts.get(key, 0) + 1
        first_matches.setdefault(req, matched)
        if per_req_attempts[key] == 1:
            if matched["full"] != item["oracle_tokens"] or matched["joint"] != item["oracle_tokens"]:
                raise AssertionError(f"first match mismatch {label}/{item['send_position']}: {matched} oracle={item['oracle_tokens']}")
        return matched

    max_cycles = 20000
    while waiting or active or chunked_req is not None:
        progress_cycles += 1
        if progress_cycles > max_cycles:
            raise RuntimeError(f"scheduler made no bounded completion: {label}; active={len(active)} waiting={len(waiting)} chunked={chunked_req is not None}")
        running = _running_batch(cache, allocator, active)
        adder = _adder(cache, allocator, running, request_retirer)
        budget = adder.memory_budget
        if not isinstance(budget, ChainPrefillBudget):
            raise AssertionError(f"native chain prefill budget missing: {type(budget).__name__}")
        prefill_budget_passes[type(budget).__name__] += 1
        pass_matches = {}
        if chunked_req is not None:
            capture_state["item"] = req_items[chunked_req]
            chunked_req.init_next_round_input()
            resumed = chunked_req
            result = adder.add_chunked_req(resumed)
            if result is None:
                chunked_req = None
            elif resumed not in adder.can_run_list:
                defers.append({"rid": resumed.rid, "reason": "chunk-continuation-no-budget"})
                result = None
            else:
                pass_matches[resumed] = req_matches[resumed]

        scheduler_result = AddReqResult.CONTINUE
        candidate_count = 0
        while waiting and scheduler_result is AddReqResult.CONTINUE:
            held_rows = sum(req.kv.holds_kv for req in adder.can_run_list)
            row_budget = cache.req_to_token_pool.available_size() + held_rows
            active_running = len(active) + int(chunked_req is not None)
            num_allocatable = min(MAX_RUNNING - active_running, row_budget)
            if len(adder.can_run_list) >= max(0, num_allocatable):
                break
            item = waiting[0]
            capture_state["item"] = item
            req = next((r for r, ri in req_items.items() if ri is item), None)
            if req is None:
                req = _new_req(item)
                req_items[req] = item
                match = match_and_record(req, item)
                req_matches[req] = match
            else:
                match = match_and_record(req, item)
                req_matches[req] = match
            result = adder.add_one_req(
                req, has_chunked_req=(chunked_req is not None), truncation_align_size=None
            )
            added = bool(adder.can_run_list and req is adder.can_run_list[-1])
            candidate_count += 1
            if added:
                waiting.popleft()
                pass_matches[req] = match
                admits.append({"rid": req.rid, "send_position": item.get("send_position"), "decision": result.name, "added": True})
            else:
                scheduler_result = result
                defers.append({"rid": req.rid, "send_position": item.get("send_position"), "reason": result.name})
                if result is AddReqResult.UNSCHEDULABLE:
                    raise RuntimeError(f"native PrefillAdder marked request unschedulable: {label}/{item.get('send_position')}")
            if result is not AddReqResult.CONTINUE:
                scheduler_result = result
                break

        if not adder.can_run_list:
            # Existing decodes release resources; a no-progress pass with no owner is a deadlock.
            if not active:
                head = waiting[0] if waiting else None
                raise RuntimeError(f"unschedulable/no-owner wait in {label}: result={scheduler_result}, head={None if head is None else head.get('send_position')}")
        else:
            prefill_batch_sizes.append(len(adder.can_run_list))
            extents = [int(req.extend_len) for req in adder.can_run_list]
            if sum(extents) > CHUNK:
                raise AssertionError(f"native PrefillAdder exceeded shared {CHUNK}-token input budget: {extents}")
            max_batch = max(max_batch, len(adder.can_run_list))
            new_rows = [req for req in adder.can_run_list if not req.kv.holds_kv]
            # This is the same fail-loud request-row acquisition as alloc_for_extend.
            if new_rows and cache.req_to_token_pool.alloc(new_rows) is None:
                raise RuntimeError("admitted PrefillAdder batch could not acquire request rows")
            batch_rows = [int(req.kv.req_pool_idx) for req in adder.can_run_list]
            if len(batch_rows) != len(set(batch_rows)):
                raise AssertionError(f"Prefill batch shares request rows: {batch_rows}")
            for req in adder.can_run_list:
                item = req_items[req]
                capture_state["item"] = item
                chunk = _apply_prefill_chunk(cache, req, first=(req in new_rows))
                observe_resident(resident_peak, allocator)
                chunks.append({"rid": req.rid, "request_row": int(req.kv.req_pool_idx), **chunk})
                if req.extend_end < len(req.full_untruncated_fill_ids):
                    if chunked_req is not None and chunked_req is not req:
                        raise AssertionError("upstream single chunked_req invariant violated")
                    chunked_req = req
                else:
                    if req not in active:
                        active.append(req)
                    req_decode[req] = {
                        "item": item,
                        "decode_forwarded": len(req.output_ids),
                    }
            if adder.new_chunked_req is not None:
                chunked_req = adder.new_chunked_req

        prefill_budget_questions += len(budget._answers)
        prefill_budget_demands += len(budget._demands)
        peak_pending_request_rows = max(peak_pending_request_rows, budget.pending_request_rows)
        peak_pending_state_slots = max(peak_pending_state_slots, budget.pending_state_slots)
        if adder.preempt_list:
            preempted = list(adder.preempt_list)
            prefill_retractions += len(preempted)
            active[:] = list(running.reqs)
            waiting.extendleft(req_items[req] for req in preempted[::-1])

        max_active = max(max_active, len(active) + int(chunked_req is not None))
        if len(active) + int(chunked_req is not None) > MAX_RUNNING:
            raise AssertionError("max-running-requests=32 exceeded")
        held_reqs = [req for req in active if req.kv.holds_kv]
        if chunked_req is not None and chunked_req.kv.holds_kv:
            held_reqs.append(chunked_req)
        held_rows = [int(req.kv.req_pool_idx) for req in held_reqs]
        if len(held_rows) != len(set(held_rows)):
            raise AssertionError(f"simultaneous requests share request rows: {held_rows}")
        # Production's ScheduleBatch capacity gate: no synthetic available-size verdict.
        if active:
            decode_batch = _running_batch(cache, allocator, active)
            capture_state["item"] = req_items[active[0]]
            decode_demand = int(decode_batch.new_tokens_required_next_decode())
            resident_before_check = K._pool_residency(allocator)
            protected_before_check = {
                "full": int(cache.tree_core.component_protected_size(D.ComponentType.FULL)),
                "swa": int(cache.tree_core.component_protected_size(D.ComponentType.SWA)),
            }
            victim_start = len(victim_events)
            reclaim_start = capacity_events.calls
            decode_fits = decode_batch.check_decode_mem()
            if not decode_fits:
                retraction_attempts += 1
                failure = {
                    "label": label,
                    "stage": "before_decode",
                    "send_position": req_items[active[0]].get("send_position"),
                    "active_before": [
                        {
                            "rid": req.rid,
                            "send_position": req_items[req].get("send_position"),
                            "prompt_sha": req_items[req].get("prompt_sha"),
                            "oracle_tokens": int(req_items[req]["oracle_tokens"]),
                            "first_business_match": first_matches.get(req),
                            "latest_admission_match": req_matches.get(req),
                            "output_tokens_forwarded": len(req.output_ids),
                            "request_row": int(req.kv.req_pool_idx),
                            "request_lock_held": req.lock is not None,
                            "request_kv_held": bool(req.kv.holds_kv),
                            "request_kv_allocated_len": int(req.kv.kv_allocated_len),
                            "request_cache_protected_len": int(req.kv.cache_protected_len),
                        }
                        for req in active
                    ],
                    "waiting_count": len(waiting),
                    "waiting_head": None if not waiting else waiting[0].get("send_position"),
                    "chunked_send_position": (
                        None if chunked_req is None else req_items[chunked_req].get("send_position")
                    ),
                    "decode_demand_tokens": decode_demand,
                    "resident_before_check": resident_before_check,
                    "direct_available_bytes_before_check": max(
                        0,
                        int(allocator.arena.total_bytes)
                        - int(sink_bytes)
                        - int(resident_before_check["resident_kv_bytes"]),
                    ),
                    "protected_before_check": protected_before_check,
                    "request_owned_tokens_before_check": sum(
                        max(0, int(req.kv.kv_allocated_len) - int(req.kv.cache_protected_len))
                        for req in active
                    ),
                    "pending_prefill": {
                        "request_rows": int(budget.pending_request_rows),
                        "state_slots": int(budget.pending_state_slots),
                        "demand_shapes": len(budget._demands),
                        "allocator_questions": len(budget._answers),
                    },
                    "joint_reclaim_calls_during_check": capacity_events.calls - reclaim_start,
                    "joint_victims_during_check": victim_events[victim_start:],
                }
                resident_after_check = K._pool_residency(allocator)
                failure["resident_after_check"] = resident_after_check
                failure["protected_after_check"] = {
                    "full": int(cache.tree_core.component_protected_size(D.ComponentType.FULL)),
                    "swa": int(cache.tree_core.component_protected_size(D.ComponentType.SWA)),
                }
                retracted, _, aborted = decode_batch.retract_decode(request_retirer)
                active[:] = list(decode_batch.reqs)
                failure["retracted"] = [
                    {
                        "rid": req.rid,
                        "send_position": req_items[req].get("send_position"),
                        "output_tokens_forwarded": len(req.output_ids),
                    }
                    for req in retracted
                ]
                failure["aborted"] = [
                    {
                        "rid": req.rid,
                        "send_position": req_items[req].get("send_position"),
                        "finished_reason": str(req.finished_reason),
                    }
                    for req in aborted
                ]
                failure["active_after_retraction"] = [req.rid for req in active]
                failure["resident_after_retraction"] = K._pool_residency(allocator)
                failure["protected_after_retraction"] = {
                    "full": int(cache.tree_core.component_protected_size(D.ComponentType.FULL)),
                    "swa": int(cache.tree_core.component_protected_size(D.ComponentType.SWA)),
                }
                failure["joint_reclaim_calls_through_retraction"] = (
                    capacity_events.calls - reclaim_start
                )
                failure["joint_victims_through_retraction"] = victim_events[victim_start:]
                if len(decode_capacity_failures) < 8:
                    decode_capacity_failures.append(failure)
                decode_retracted_requests += len(retracted)
                aborted_retractions.extend(failure["aborted"])
                if aborted:
                    raise CellFailure(
                        f"native Decode retraction aborted requests in {label}", failure
                    )
                waiting.extendleft(req_items[req] for req in reversed(retracted))
                if active:
                    fits_after_retraction = bool(decode_batch.check_decode_mem())
                    failure["decode_fits_after_retraction"] = fits_after_retraction
                    if not fits_after_retraction:
                        raise CellFailure(
                            f"native Decode retraction did not restore capacity in {label}", failure
                        )
                    decode_batches.append({
                        "active": len(active), "fits": True, "after_retraction": True
                    })
                if not active:
                    continue
            else:
                decode_batches.append({"active": len(active), "fits": True})
            for req in list(active):
                item = req_items[req]
                capture_state["item"] = item
                if adder.can_run_list and len(req.output_ids) > 0:
                    overlap_prefill_decode += 1
                _decode_one(cache, req, req_decode[req])
                observe_resident(resident_peak, allocator)
            finished = [req for req in active if req_decode[req]["decode_forwarded"] == len(req_items[req]["output"]) - 1]
            for req in finished:
                item = req_items[req]
                _finish_req(cache, manager, item, req, first_matches[req], endpoint_rows)
                active.remove(req)
                del req_decode[req]

        if not waiting and chunked_req is None and not active:
            break
        if candidate_count == 0 and not adder.can_run_list and not active and waiting:
            raise RuntimeError(f"no scheduler progress in {label}")

    if waiting or active or chunked_req is not None:
        raise AssertionError(f"unfinished scheduler state: {label}")
    if expected is not None:
        if len(endpoint_rows) != 40 or sum(x["oracle"] for x in endpoint_rows) != expected["oracle"]:
            raise AssertionError(f"last-round request/oracle total mismatch: {label}")
        if any(x["oracle"] != x["full"] or x["oracle"] != x["joint"] for x in endpoint_rows):
            raise AssertionError(f"last-round hit mismatch: {label}")
    return {
        "label": label,
        "completed": len(endpoint_rows),
        "oracle": sum(x["oracle"] for x in endpoint_rows),
        "full": sum(x["full"] for x in endpoint_rows),
        "joint": sum(x["joint"] for x in endpoint_rows),
        "matches": endpoint_rows,
        "admissions": len(admits),
        "deferrals": defers,
        "prefill_chunks": chunks,
        "prefill_batch_size_distribution": dict(sorted(Counter(prefill_batch_sizes).items())),
        "prefill_batch_max_reqs": max_batch,
        "decode_batches": len(decode_batches),
        "decode_batch_min_max": [min((x["active"] for x in decode_batches), default=0), max((x["active"] for x in decode_batches), default=0)],
        "decode_batch_size_distribution": dict(sorted(Counter(x["active"] for x in decode_batches).items())),
        "first_business_matches": [
            {"rid": req.rid, "send_position": req_items[req].get("send_position"), **first_matches[req]}
            for req in first_matches
        ],
        "active_peak_including_chunked": max_active,
        "prefill_decode_overlap_ticks": overlap_prefill_decode,
        "repeat_admission_match_attempts": sum(max(0, n - 1) for n in per_req_attempts.values()),
        "prefill_budget_classes": dict(prefill_budget_passes),
        "prefill_budget_allocator_questions": prefill_budget_questions,
        "prefill_budget_demand_shapes": prefill_budget_demands,
        "peak_pending_request_rows_per_schedule_pass": peak_pending_request_rows,
        "peak_pending_state_slots_per_schedule_pass": peak_pending_state_slots,
        "native_prefill_retractions": prefill_retractions,
        "native_decode_retracted_requests": decode_retracted_requests,
        "decode_capacity_failures": decode_capacity_failures,
        "native_decode_retraction_attempts": retraction_attempts,
        "native_aborted_retractions": aborted_retractions,
        "native_joint_victim_count": None,
    }


def replay_prelude(
    cache, allocator, manager, fixture, condition, capacity_events, capture_state, resident_peak
):
    for item in fixture[:760]:
        capture_state["item"] = item
        row = K._run_one(cache, allocator, item, capacity_events)
        observe_resident(resident_peak, allocator)
        observe_request_peak(resident_peak, row, allocator)
        if row["full_hit_tokens"] != item["oracle_tokens"] or row["joint_prefix_tokens"] != item["oracle_tokens"]:
            raise AssertionError(f"prelude lost frozen K prefix at send {item['send_position']}: {row['full_hit_tokens']}/{row['joint_prefix_tokens']}/{item['oracle_tokens']}")
        manager.after_request(item, row, compact=True)
    ledger = manager.protected_ledger_check()
    expected_full = {"E": 962_553, "F": 972_753}[condition]
    if ledger["full_protected_tokens"] != expected_full or ledger["swa_protected_tokens"] != 40_920:
        raise AssertionError(f"prelude does not reproduce K round-18 protected state: {ledger}")
    return {"requests": 760, "oracle": EXPECTED_PRIOR[condition], "protected": ledger}


def run_cell(condition: str, phase: str):
    fixture, order = read_fixture(condition)
    if phase == "smoke":
        # A deterministic 5,000-token cold prompt forces 2048/2048/904 native chunks.
        base = fixture[0]
        prompt = [1_600_000_000 + i for i in range(5_500)]
        output = [1_700_000_000 + i for i in range(256)]
        item = {"send_position": -1, "client": 0, "round": 0, "prompt": prompt, "output": output, "oracle_tokens": 0, "prompt_sha": K.d._token_hash(prompt)}
        second_prompt = [1_800_000_000 + i for i in range(1024)]
        item2 = {"send_position": -2, "client": 1, "round": 0, "prompt": second_prompt, "output": output, "oracle_tokens": 0, "prompt_sha": K.d._token_hash(second_prompt)}
        items = [item, item2]
        expected = None
    else:
        items = fixture[760:800]
        expected = {"oracle": EXPECTED_LAST_ROUND[condition]}

    cache, allocator, runtime = build(condition)
    endpoint_manager = K.EndpointManager(cache, allocator)
    capacity_events = CapacitySummary()
    K.attach_unified_capacity_accounting(cache, allocator, capacity_events, sink_bytes=runtime["sink_bytes"])
    victim_events: list[dict] = []
    capture_state = {"item": items[0]}
    resident_peak = {}
    K.attach_joint_victim_capture(cache, capture_state, victim_events, detailed=False)
    prelude = None
    if phase == "full":
        prelude = replay_prelude(
            cache, allocator, endpoint_manager, fixture, condition,
            capacity_events, capture_state, resident_peak
        )
        # Use the unmodified final-round identities after the 760-send rebuild.
    result = _run_schedule(
        cache, allocator, endpoint_manager, items,
        label=f"{condition}-{phase}", expected=expected,
        capture_state=capture_state, resident_peak=resident_peak,
        capacity_events=capacity_events, victim_events=victim_events,
        sink_bytes=runtime["sink_bytes"],
    )
    if resident_peak.get("resident_kv_bytes", 0) + runtime["sink_bytes"] > runtime["arena_bytes"]:
        raise AssertionError("sampled simultaneous KV peak plus padding sink exceeded KVArena")
    result["native_joint_victim_count"] = len(victim_events)
    pool_peak = K._pool_residency(allocator)
    pre_cleanup = endpoint_manager.protected_ledger_check()
    cleanup = endpoint_manager.cleanup()
    conservation = {
        "allocator_errors": allocator.verify_byte_accounting(),
        "request_rows_available": cache.req_to_token_pool.available_size(),
        "expected_request_rows": K.CLIENTS,
        "protected_full": int(cache.tree_core.component_protected_size(D.ComponentType.FULL)),
        "protected_swa": int(cache.tree_core.component_protected_size(D.ComponentType.SWA)),
        "cleanup_records": cleanup["remaining_records"],
        "cleanup_protected_full": cleanup["full_protected_after_cleanup"],
        "cleanup_protected_swa": cleanup["swa_protected_after_cleanup"],
        "mapping": I._actual_swa_mapping_audit(cache, allocator),
    }
    if conservation["allocator_errors"] or conservation["request_rows_available"] != K.CLIENTS or conservation["cleanup_records"] or conservation["cleanup_protected_full"] or conservation["cleanup_protected_swa"]:
        raise AssertionError(f"final ownership conservation failed: {conservation}")
    return {
        "condition": condition,
        "phase": phase,
        "runtime": runtime,
        "prelude": prelude,
        "schedule": result,
        "protected_before_cleanup": pre_cleanup,
        "resident_after_run": pool_peak,
        "resident_peak_during_allocations": resident_peak,
        "peak_kv_plus_sink_bytes": resident_peak.get("resident_kv_bytes", 0) + runtime["sink_bytes"],
        "native_joint_victims": victim_events,
        "capacity_reclaims": capacity_events.summary(),
        "conservation": conservation,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("smoke", "full"), required=True)
    parser.add_argument("--condition", choices=("E", "F"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        result = run_cell(args.condition, args.phase)
    except Exception as exc:
        failure_path = args.out / f"{args.phase}-{args.condition}-failure.json"
        payload = {
            "condition": args.condition,
            "phase": args.phase,
            "status": "FAIL",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "evidence": getattr(exc, "evidence", {}),
        }
        failure_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        print(json.dumps({"failure": str(exc), "evidence": str(failure_path)}), flush=True)
        raise
    output_path = args.out / f"{args.phase}-{args.condition}.json"
    output_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(output_path), "completed": result["schedule"]["completed"], "oracle": result["schedule"]["oracle"], "active_peak": result["schedule"]["active_peak_including_chunked"]}), flush=True)


if __name__ == "__main__":
    main()
