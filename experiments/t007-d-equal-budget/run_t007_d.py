#!/usr/bin/env python3
"""CPU-only equal-KV-budget Full/SWA lifecycle experiment for T007-D."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from array import array
from pathlib import Path

import numpy as np

# The shared test utility indexes CUDA_VISIBLE_DEVICES when imported. Point it
# at a nonexistent physical ordinal so its import works while CUDA stays hidden.
os.environ["CUDA_VISIBLE_DEVICES"] = "1"
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "test/registered/unit/mem_cache"))

from sglang.srt.managers.req_types import FINISH_LENGTH
from sglang.srt.managers.schedule_batch import Req
from sglang.srt.mem_cache.allocation import alloc_token_slots, retire_window
from sglang.srt.mem_cache.common import checkpoint_kv_cache, release_kv_cache
from sglang.srt.mem_cache.unified_cache.component_type import ComponentType
from sglang.srt.mem_cache.unified_cache.tree_core_registry import (
    register_tree_core_backend,
)
from sglang.srt.sampling.sampling_params import SamplingParams
from sglang.test.kits.unified_radix_cache.rust_unified_tree_core_inspector import (
    RustUnifiedTreeCoreInspector,
)
from unittest import TestCase
from test_rust_tree_core_integration import _swa_cache


PAGE = 1
WINDOW = 1023
CHUNK = 2048
CLIENTS = 40
ROUNDS = 20
PROMPT_LEN = 1024
OUTPUT_LEN = 256
FULL_PROD = 1_123_829
SWA_PROD = 40_960
FULL_BYTES_PER_TOKEN = 8_192
SWA_BYTES_PER_TOKEN = 163_840
KV_BUDGET_BYTES = FULL_PROD * FULL_BYTES_PER_TOKEN + SWA_PROD * SWA_BYTES_PER_TOKEN
CAPACITY_CANDIDATES = {
    "swa-51200": (KV_BUDGET_BYTES - 51_200 * SWA_BYTES_PER_TOKEN)
    // FULL_BYTES_PER_TOKEN,
    "swa-52480": (KV_BUDGET_BYTES - 52_480 * SWA_BYTES_PER_TOKEN)
    // FULL_BYTES_PER_TOKEN,
}
DATASET = Path("/data/sglang-hicache/datasets/ShareGPT_V3_unfiltered_cleaned_split.json")
MODEL = "/data/sglang-hicache/gemma4-12b/model"
M06_HASHES = ROOT / "control/sglang-1.0-gemma4-12b-l3-final-acceptance/runs/m06-acceptance-20261212T024900Z/cells/c8-l1/hashes.jsonl"
MODEL_CONFIG = Path(MODEL) / "config.json"


def model_kv_geometry() -> dict:
    """Recompute the production MHA pool geometry from the served model config."""
    config = json.loads(MODEL_CONFIG.read_text())
    full_layers = config["layer_types"].count("full_attention")
    swa_layers = config["layer_types"].count("sliding_attention")
    element_bytes = 1  # M06 C-8 launches with --kv-cache-dtype fp8_e5m2.
    full_bytes = (
        config["num_key_value_heads"]
        * (config["head_dim"] + config["v_head_dim"])
        * element_bytes
        * full_layers
    )
    swa_bytes = (
        config["swa_num_key_value_heads"]
        * (config["swa_head_dim"] + config["swa_v_head_dim"])
        * element_bytes
        * swa_layers
    )
    return {
        "config_path": str(MODEL_CONFIG),
        "kv_cache_dtype": "fp8_e5m2",
        "element_bytes": element_bytes,
        "full_layers": full_layers,
        "swa_layers": swa_layers,
        "full_bytes_per_token": full_bytes,
        "swa_bytes_per_token": swa_bytes,
    }


def _register_inspector() -> None:
    name = "t007_d_rust_inspector"
    try:
        register_tree_core_backend(name, lambda params, components: RustUnifiedTreeCoreInspector(params))
    except ValueError as exc:
        if "already registered" not in str(exc):
            raise


def build_cache(full_capacity: int, swa_capacity: int):
    if torch.cuda.is_available():
        raise RuntimeError("T007-D must run with CUDA hidden")
    _register_inspector()
    from sglang.srt.environ import envs

    cache, allocator = _swa_cache(
        window=WINDOW,
        page_size=PAGE,
        backend="t007_d_rust_inspector",
        full_capacity=full_capacity,
        swa_capacity=swa_capacity,
        max_num_reqs=CLIENTS,
        max_context_len=32768,
        physical_head_dim=1,
    )
    return cache, allocator


def _token_hash(tokens: list[int]) -> str:
    return hashlib.sha256(",".join(map(str, tokens)).encode()).hexdigest()[:16]


def build_fixture() -> tuple[list[dict], list[dict]]:
    """Call the M06 fixture generator with its seed and compare exact send hashes."""
    if not DATASET.is_file() or not M06_HASHES.is_file():
        raise FileNotFoundError(f"M06 fixture inputs missing: {DATASET}, {M06_HASHES}")
    from sglang.benchmark.datasets.random import sample_random_requests
    from sglang.benchmark.utils import get_tokenizer

    random.seed(42)
    np.random.seed(42)
    tokenizer = get_tokenizer(MODEL)
    first = sample_random_requests(
        input_len=PROMPT_LEN,
        output_len=OUTPUT_LEN,
        num_prompts=CLIENTS,
        range_ratio=1.0,
        tokenizer=tokenizer,
        dataset_path=str(DATASET),
        random_sample=True,
        return_text=False,
    )
    sub_questions = sample_random_requests(
        input_len=PROMPT_LEN,
        output_len=OUTPUT_LEN,
        num_prompts=CLIENTS * (ROUNDS - 1),
        range_ratio=1.0,
        tokenizer=tokenizer,
        dataset_path=str(DATASET),
        random_sample=True,
        return_text=False,
    )
    histories = {i: list(first[i].prompt) for i in range(CLIENTS)}
    fixed_history_rngs = {
        i: random.Random(42 * 100003 + i) for i in range(CLIENTS)
    }
    simulated_output_rngs = {
        i: random.Random(42 * 100003 + 500_000_000 + i)
        for i in range(CLIENTS)
    }
    offsets = {i: i * (ROUNDS - 1) for i in range(CLIENTS)}
    outputs: dict[tuple[int, int], list[int]] = {}
    fixed_history_outputs: dict[tuple[int, int], list[int]] = {}
    prompts: dict[tuple[int, int], list[int]] = {}
    for client in range(CLIENTS):
        for round_id in range(ROUNDS):
            prompts[client, round_id] = list(histories[client])
            fixed_history_output = [
                fixed_history_rngs[client].randrange(1000, 200000)
                for _ in range(OUTPUT_LEN)
            ]
            fixed_history_outputs[client, round_id] = fixed_history_output
            generated = [
                simulated_output_rngs[client].randrange(1000, 200000)
                for _ in range(OUTPUT_LEN)
            ]
            outputs[client, round_id] = generated
            histories[client].extend(fixed_history_output)
            if round_id + 1 < ROUNDS:
                histories[client].extend(
                    sub_questions[offsets[client] + round_id].prompt
                )

    order = [json.loads(line) for line in M06_HASHES.read_text().splitlines()]
    if len(order) != CLIENTS * ROUNDS:
        raise AssertionError(f"expected 800 M06 send records, got {len(order)}")
    seen: dict[int, int] = {i: 0 for i in range(CLIENTS)}
    fixture = []
    for position, record in enumerate(order):
        client = int(record["client"])
        round_id = seen[client]
        seen[client] += 1
        prompt = prompts[client, round_id]
        generated = outputs[client, round_id]
        expected = {"len": len(prompt), "sha": _token_hash(prompt)}
        if expected != {"len": record["len"], "sha": record["sha"]}:
            raise AssertionError(
                f"fixture mismatch at send={position} client={client} round={round_id}: "
                f"generated={expected} M06={record}"
            )
        fixture.append(
            {
                "send_position": position,
                "client": client,
                "round": round_id,
                "prompt": prompt,
                "output": generated,
                "fixed_history_output": fixed_history_outputs[client, round_id],
                "prompt_sha": expected["sha"],
                "oracle_tokens": 0
                if round_id == 0
                else max(0, len(prompt) - PROMPT_LEN - OUTPUT_LEN),
                "cache_output_differs_from_fixed_history": (
                    generated != fixed_history_outputs[client, round_id]
                ),
            }
        )
    if any(n != ROUNDS for n in seen.values()):
        raise AssertionError(f"incomplete per-client histories: {seen}")
    if max(len(row["prompt"]) + OUTPUT_LEN for row in fixture) > 32768:
        raise AssertionError("fixture exceeds the required 32,768-token context")
    return fixture, order


def node_snapshot(cache, node_id) -> dict:
    core = cache.tree_core
    if node_id is None or not core.contains_node(node_id):
        return {"node_id": node_id, "present": False}
    row = {"node_id": node_id, "present": True}
    for comp, name in ((ComponentType.FULL, "full"), (ComponentType.SWA, "swa")):
        value = core.get_component_device_value(node_id, comp)
        row[name] = None if value is None else value.tolist()
        row[f"{name}_device_lock"] = core.get_component_device_lock_ref(node_id, comp)
        row[f"{name}_in_lru"] = core.is_node_in_device_lru(node_id, comp)
        row[f"{name}_lru_rank"] = (
            core.get_component_device_lru_node_ids(comp).index(node_id)
            if core.is_node_in_device_lru(node_id, comp)
            else None
        )
    return row


def path_snapshot(cache, node_id) -> list[dict]:
    """Read a matched node and its ancestors without issuing another cache match."""
    core = cache.tree_core
    root = cache.root_node_handle()
    path = []
    node = node_id
    while node is not None and node != root:
        if not core.contains_node(node):
            path.append(node_snapshot(cache, node))
            break
        path.append(node_snapshot(cache, node))
        node = core.get_parent_node_id(node)
    return path


def continuous_swa_value_len(cache, node_id, limit=WINDOW) -> int:
    """Count contiguous SWA values backward from a node, capped at ``limit``."""
    core = cache.tree_core
    root = cache.root_node_handle()
    length = 0
    node = node_id
    while node != root and length < limit:
        value = core.get_component_device_value(node, ComponentType.SWA)
        if value is None:
            break
        length += len(value)
        node = core.get_parent_node_id(node)
    return min(length, limit)


def full_hit_endpoint(cache, tokens: list[int], full_hit_len: int):
    """Read the Full-hit endpoint via Inspector without another cache match."""
    core = cache.tree_core
    root = cache.root_node_handle()
    node = root
    offset = 0
    while offset < full_hit_len:
        next_node = None
        for child in core.get_child_node_ids(node):
            edge = core.get_node_token_ids(child)
            take = min(len(edge), full_hit_len - offset)
            if edge[:take] != tokens[offset : offset + take]:
                continue
            if core.get_component_device_value(child, ComponentType.FULL) is None:
                continue
            next_node = child
            offset += take
            break
        if next_node is None:
            raise AssertionError(
                f"Inspector could not trace {full_hit_len} Full-hit tokens; stopped at {offset}"
            )
        node = next_node
    return node


def inspector_full_prefix_len(cache, tokens: list[int]) -> int:
    """Read longest Full prefix directly from TreeCore without matching/touching LRU."""
    core = cache.tree_core
    node = cache.root_node_handle()
    offset = 0
    while offset < len(tokens):
        next_node = None
        for child in core.get_child_node_ids(node):
            edge = core.get_node_token_ids(child)
            take = min(len(edge), len(tokens) - offset)
            if edge[:take] != tokens[offset : offset + take]:
                continue
            if core.get_component_device_value(child, ComponentType.FULL) is None:
                continue
            next_node = child
            offset += take
            break
        if next_node is None:
            break
        node = next_node
    return offset


def pool_snapshot(cache, allocator) -> dict:
    core = cache.tree_core
    return {
        "full_available": allocator.full_available_size(),
        "swa_available": allocator.swa_available_size(),
        "full_evictable": core.component_evictable_size(ComponentType.FULL),
        "swa_evictable": core.component_evictable_size(ComponentType.SWA),
        "full_protected": core.component_protected_size(ComponentType.FULL),
        "swa_protected": core.component_protected_size(ComponentType.SWA),
    }


def retained_prompt_generated_occupancy(cache, prior_items: list[dict]) -> dict:
    """Classify resident Inspector values by the prior prompt/output sequences."""
    core = cache.tree_core
    prior = [
        (len(item["prompt"]), item["prompt"] + item["output"][:-1])
        for item in prior_items
    ]
    counts = {
        "full_prompt": 0,
        "full_generated": 0,
        "full_unattributed": 0,
        "swa_prompt": 0,
        "swa_generated": 0,
        "swa_unattributed": 0,
    }

    def walk(parent, prefix, candidates):
        for node in core.get_child_node_ids(parent):
            edge = core.get_node_token_ids(node)
            path_tokens = prefix + edge
            resident_starts = {}
            for component, label in (
                (ComponentType.FULL, "full"),
                (ComponentType.SWA, "swa"),
            ):
                values = core.get_component_device_value(node, component)
                resident_starts[label] = (
                    max(0, len(edge) - len(values)) if values is not None else None
                )
            matching = candidates
            for offset, token in enumerate(edge):
                position = len(prefix) + offset
                matching = [
                    (prompt_len, sequence)
                    for prompt_len, sequence in matching
                    if position < len(sequence) and sequence[position] == token
                ]
                classification = (
                    "unattributed"
                    if not matching
                    else (
                        "prompt"
                        if any(position < prompt_len for prompt_len, _ in matching)
                        else "generated"
                    )
                )
                for label, start in resident_starts.items():
                    if start is not None and offset >= start:
                        counts[f"{label}_{classification}"] += 1
            walk(node, path_tokens, matching)

    walk(cache.root_node_handle(), [], prior)
    counts["full_total_inspector_values"] = sum(
        counts[f"full_{kind}"] for kind in ("prompt", "generated", "unattributed")
    )
    counts["swa_total_inspector_values"] = sum(
        counts[f"swa_{kind}"] for kind in ("prompt", "generated", "unattributed")
    )
    return counts


def _attach_accounting(cache, allocator, events: list[dict], context: dict) -> None:
    original_evict_for_alloc = cache.evict_for_alloc
    original_evict = cache.evict
    first_swa_shortfall_snapshot = None

    def evict_for_alloc(demand):
        nonlocal first_swa_shortfall_snapshot
        full_available_before = allocator.full_available_size()
        swa_available_before = allocator.swa_available_size()
        full_demand = demand.full_tokens
        window_demand = dict(demand.window_tokens)
        swa_demand = window_demand.get("swa", 0)
        full_shortfall = max(0, full_demand - full_available_before)
        swa_shortfall = max(0, swa_demand - swa_available_before)
        occupancy_before = None
        if swa_shortfall and first_swa_shortfall_snapshot is None:
            occupancy_before = retained_prompt_generated_occupancy(
                cache, context["prior_items"]
            )
            first_swa_shortfall_snapshot = occupancy_before
        result = original_evict_for_alloc(demand)
        event = {
                "path": "evict_for_alloc",
                "send_position": context["item"]["send_position"],
                "client": context["item"]["client"],
                "round": context["item"]["round"],
                "full_available_before": full_available_before,
                "swa_available_before": swa_available_before,
                "full_demand": full_demand,
                "window_demand": window_demand,
                "full_shortfall": full_shortfall,
                "swa_shortfall": swa_shortfall,
                "full_evicted": result.num_tokens_evicted,
                "window_evicted": dict(result.window_num_tokens_evicted),
            }
        if occupancy_before is not None:
            event["retained_branch_occupancy_before_first_swa_shortfall"] = occupancy_before
        if (
            first_swa_shortfall_snapshot is not None
            and not any(e.get("first_swa_capacity_reclaim") for e in events)
            and sum(event["window_evicted"].values()) > 0
        ):
            event["first_swa_capacity_reclaim"] = True
            event["retained_branch_occupancy_before_first_swa_shortfall"] = (
                first_swa_shortfall_snapshot
            )
        events.append(event)
        return result

    def evict(params):
        full_available_before = allocator.full_available_size()
        swa_available_before = allocator.swa_available_size()
        result = original_evict(params)
        events.append(
            {
                "path": "evict",
                "send_position": context["item"]["send_position"],
                "client": context["item"]["client"],
                "round": context["item"]["round"],
                "full_available_before": full_available_before,
                "swa_available_before": swa_available_before,
                "full_demand": params.num_tokens,
                "window_demand": dict(params.window_num_tokens),
                "full_shortfall": max(0, params.num_tokens - full_available_before),
                "swa_shortfall": max(
                    0,
                    sum(params.window_num_tokens.values()) - swa_available_before,
                ),
                "full_evicted": result.num_tokens_evicted,
                "window_evicted": dict(result.window_num_tokens_evicted),
            }
        )
        return result

    cache.evict_for_alloc = evict_for_alloc
    cache.evict = evict


def _lcp_len(left: list[int], right: list[int]) -> int:
    matched = 0
    for a, b in zip(left, right):
        if a != b:
            break
        matched += 1
    return matched


def prepare_history_fixture(
    fixture: list[dict], *, continuous_history: bool, checkpoint_on_finish: bool
) -> list[dict]:
    """Select the deterministic decode stream and compute non-additive reuse oracles."""
    cache_history: list[tuple[int, list[int]]] = []
    by_send = []
    for original in fixture:
        item = dict(original)
        if continuous_history:
            item["output"] = list(item["fixed_history_output"])
        prompt = item["prompt"]
        same = [
            _lcp_len(sequence, prompt)
            for client, sequence in cache_history
            if client == item["client"]
        ]
        cross = [
            _lcp_len(sequence, prompt)
            for client, sequence in cache_history
            if client != item["client"]
        ]
        item["oracle_same_client_tokens"] = max(same, default=0)
        item["oracle_cross_client_tokens"] = max(cross, default=0)
        # These prefix candidates overlap at token zero; adding them would double
        # count shared prefixes. Their union is the better of the two LCPs.
        item["oracle_tokens"] = max(
            item["oracle_same_client_tokens"],
            item["oracle_cross_client_tokens"],
        )
        # The Oracle follows the modeled cache history, regardless of checkpoint
        # policy. Continuous cells set output to the fixture's next-round history,
        # so the previous prompt plus 255 forwarded outputs can match. In fixed
        # history cells the simulated output intentionally diverges from the
        # fixture's next prompt, so only the previous prompt is reusable.
        oracle_history = prompt + item["output"][:-1]
        cache_history.append((item["client"], oracle_history))
        by_send.append(item)
    if continuous_history:
        for item in by_send:
            if item["round"] > 0:
                previous = next(
                    prior
                    for prior in reversed(by_send[: item["send_position"]])
                    if prior["client"] == item["client"]
                )
                expected = len(previous["prompt"]) + OUTPUT_LEN - 1
                if item["oracle_same_client_tokens"] != expected:
                    raise AssertionError(
                        "continuous-history oracle differs from previous prompt + "
                        f"255 forwarded outputs at send {item['send_position']}: "
                        f"{item['oracle_same_client_tokens']} != {expected}"
                    )
    return by_send


def run_request(
    cache,
    allocator,
    item: dict,
    evictions: list[dict],
    prior_node_id=None,
    prior_prompt_node_id=None,
    checkpoint_on_finish: bool = True,
) -> dict:
    tokens = item["prompt"]
    generated = item["output"]
    req = Req(
        rid=f"t007-b-c{item['client']:02d}-r{item['round']:02d}",
        origin_input_text="",
        origin_input_ids=array("q", tokens),
        sampling_params=SamplingParams(temperature=0, max_new_tokens=len(generated)),
    )
    if cache.req_to_token_pool.alloc([req]) is None:
        raise RuntimeError("request row pool exhausted")
    observed = []
    prior_node_before_match = None
    prior_prompt_path_before_match = None
    prior_pool_before_match = None
    original_match = cache.match_prefix

    def capture_match(params):
        nonlocal prior_node_before_match, prior_pool_before_match
        nonlocal prior_prompt_path_before_match
        if prior_node_id is not None:
            prior_node_before_match = node_snapshot(cache, prior_node_id)
            prior_pool_before_match = pool_snapshot(cache, allocator)
        if prior_prompt_node_id is not None:
            prior_prompt_path_before_match = path_snapshot(
                cache, prior_prompt_node_id
            )
        result = original_match(params)
        observed.append(result)
        return result

    cache.match_prefix = capture_match
    try:
        req.init_next_round_input(cache, cow_mamba=False)
    finally:
        cache.match_prefix = original_match
    prefix_len_after_req_init = req.prefix_len
    if len(observed) != 1:
        raise AssertionError(f"expected one production match, saw {len(observed)}")
    match = observed[0]
    full_hit = int(match.full_kv_hit_length)
    joint = int(match.device_prefix_len)
    swa_branch = match.swa_branching_seqlen
    matched_node = req.last_node
    state_at_match = node_snapshot(cache, matched_node)
    accepted_match_swa_contiguous = continuous_swa_value_len(cache, req.last_node)
    consensus_match_swa_contiguous = continuous_swa_value_len(
        cache, match.best_match_node
    )
    full_endpoint = full_hit_endpoint(cache, tokens, full_hit)
    # A Full hit can extend beyond SWA's retained window. Report SWA continuity
    # only within the actual logical window, even when the Full path is longer.
    full_endpoint_swa_valid = continuous_swa_value_len(
        cache, full_endpoint, limit=min(full_hit, WINDOW)
    )

    # Production takes this admission lock after matching and before any suffix
    # allocation. init_next_round_input only adopts the match; it does not lock.
    req.lock = cache.lock(req.last_node)

    prefix_indices = cache.prefix_device_indices(req)
    if len(prefix_indices) != req.prefix_len:
        raise AssertionError((len(prefix_indices), req.prefix_len))
    if req.prefix_len:
        cache.req_to_token_pool.write(
            (req.kv.req_pool_idx, slice(0, req.prefix_len)),
            prefix_indices.to(torch.int32),
        )
    req.kv.set_row_len(req.prefix_len)
    cursor = req.prefix_len
    first_suffix_protection = None
    while cursor < len(tokens):
        end = min(cursor + CHUNK, len(tokens))
        if first_suffix_protection is None and prefix_len_after_req_init > 0:
            protected_before = node_snapshot(cache, req.last_node)
            if not protected_before["present"]:
                raise AssertionError("accepted matched-prefix endpoint is missing")
            if protected_before["full_device_lock"] <= 0:
                raise AssertionError("matched Full prefix was not admission-locked")
            if protected_before["swa_device_lock"] <= 0:
                raise AssertionError("matched SWA prefix was not admission-locked")
            pool_before = pool_snapshot(cache, allocator)
            eviction_count_before = len(evictions)
        slots = alloc_token_slots(cache, end - cursor)
        if first_suffix_protection is None and prefix_len_after_req_init > 0:
            protected_after = node_snapshot(cache, req.last_node)
            if not protected_after["present"]:
                raise AssertionError("matched prefix disappeared during suffix allocation")
            if protected_after["full_device_lock"] <= 0 or protected_after["swa_device_lock"] <= 0:
                raise AssertionError("matched prefix lock was lost during suffix allocation")
            if protected_after["full"] != protected_before["full"]:
                raise AssertionError("Full matched-prefix slots changed during suffix allocation")
            if protected_after["swa"] != protected_before["swa"]:
                raise AssertionError("SWA matched-prefix slots changed during suffix allocation")
            first_suffix_protection = {
                "node_id": req.last_node,
                "prefix_len_after_req_init": prefix_len_after_req_init,
                "full_lock_before_after": [
                    protected_before["full_device_lock"],
                    protected_after["full_device_lock"],
                ],
                "swa_lock_before_after": [
                    protected_before["swa_device_lock"],
                    protected_after["swa_device_lock"],
                ],
                "full_slots_unchanged": True,
                "swa_slots_unchanged": True,
                "pool_before": pool_before,
                "pool_after_allocator_call": pool_snapshot(cache, allocator),
                "eviction_events_during_allocator_call": len(evictions)
                - eviction_count_before,
            }
        cache.req_to_token_pool.write(
            (req.kv.req_pool_idx, slice(cursor, end)), slots.to(torch.int32)
        )
        req.kv.allocate_prealloc(end)
        req.kv.commit_prealloc(end)
        req.extend_end = end
        req.full_untruncated_fill_ids = array("q", tokens)
        checkpoint_kv_cache(req, cache)
        cursor = end
    prompt_node_id = req.last_node
    pool_after_prompt_checkpoint = pool_snapshot(cache, allocator)

    # Prefill forwards every prompt token and samples output[0]. A non-speculative
    # decode forwards output[0..N-2], so the final sampled output token has no KV.
    req.output_ids = array("q")
    for index, token in enumerate(generated[:-1]):
        loc = alloc_token_slots(cache, 1)
        pos = len(tokens) + index
        cache.req_to_token_pool.write((req.kv.req_pool_idx, pos), loc[0].to(torch.int32))
        req.kv.allocate_decode(1)
        req.output_ids.append(token)
        req.full_untruncated_fill_ids = array("q", tokens) + req.output_ids
        req.extend_end = pos + 1
        retire_window(req, req.extend_end, cache)
    req.output_ids.append(generated[-1])
    req.full_untruncated_fill_ids = array("q", tokens) + req.output_ids
    req.finished_reason = FINISH_LENGTH(1)
    req.finished_len = len(generated)
    req.finished_output = True
    decode_owned_tokens_before_release = max(
        0, req.owned_kv_len() - req.kv.cache_protected_len
    )
    allocated_decode_tokens_before_release = max(
        0, req.kv.kv_allocated_len - req.kv.cache_protected_len
    )
    pool_after_decode_before_release = pool_snapshot(cache, allocator)
    prompt_state_before_release = node_snapshot(cache, prompt_node_id)
    release_kv_cache(req, cache, checkpoint=checkpoint_on_finish)
    finish_node = req.last_node
    finish_node_id = finish_node
    finish_node_state = node_snapshot(cache, finish_node_id)
    if req.lock is not None or req.kv.holds_kv:
        raise AssertionError("request release did not return row and lock")
    pool_after_release = pool_snapshot(cache, allocator)
    decode_owned_tokens_after_release = max(
        0, req.kv.kv_allocated_len - req.kv.cache_protected_len
    )
    prompt_state_after_release = node_snapshot(cache, prompt_node_id)
    if not checkpoint_on_finish:
        if decode_owned_tokens_after_release != 0:
            raise AssertionError("checkpoint=False retained request-owned decode KV")
        if not prompt_state_after_release.get("present"):
            raise AssertionError("checkpoint=False removed the published prompt node")
        if prompt_state_after_release.get("full") is None:
            raise AssertionError("checkpoint=False removed the published Full prompt KV")
        if prompt_state_after_release.get("swa") is None:
            raise AssertionError("checkpoint=False removed the published SWA prompt KV")
        if prompt_state_after_release.get("full") != prompt_state_before_release.get("full"):
            raise AssertionError("checkpoint=False changed published Full prompt values")
        if prompt_state_after_release.get("swa") != prompt_state_before_release.get("swa"):
            raise AssertionError("checkpoint=False changed published SWA prompt values")
        if pool_after_release["full_available"] < pool_after_prompt_checkpoint["full_available"]:
            raise AssertionError("checkpoint=False leaked Full decode KV after release")
        if pool_after_release["swa_available"] < pool_after_prompt_checkpoint["swa_available"]:
            raise AssertionError("checkpoint=False leaked SWA decode KV after release")
    return {
        "send_position": item["send_position"],
        "client": item["client"],
        "round": item["round"],
        "prompt_len": len(tokens),
        "prompt_sha": item["prompt_sha"],
        "oracle_same_client_tokens": item.get(
            "oracle_same_client_tokens", item["oracle_tokens"]
        ),
        "oracle_cross_client_tokens": item.get("oracle_cross_client_tokens", 0),
        "oracle_tokens": item["oracle_tokens"],
        "full_hit_tokens": full_hit,
        "swa_branching_seqlen": swa_branch,
        "swa_contiguous_valid_tokens": consensus_match_swa_contiguous,
        "consensus_match_swa_contiguous_valid_tokens": consensus_match_swa_contiguous,
        "accepted_match_swa_contiguous_valid_tokens": accepted_match_swa_contiguous,
        "full_hit_endpoint_node": full_endpoint,
        "full_hit_endpoint_swa_valid_tokens": full_endpoint_swa_valid,
        "joint_prefix_tokens": joint,
        "prefix_len_after_req_init": prefix_len_after_req_init,
        "first_invalid": item["oracle_tokens"] > joint,
        "match_node": state_at_match,
        "finish_node_id": finish_node_id,
        "finish_node": finish_node_state,
        "first_suffix_protection": first_suffix_protection,
        "lock_returned_after_release": req.lock is None,
        "prompt_node_id": prompt_node_id,
        "prompt_path_after_release": path_snapshot(cache, prompt_node_id),
        "checkpoint_on_finish": checkpoint_on_finish,
        "decode_owned_tokens_before_release": decode_owned_tokens_before_release,
        "allocated_decode_tokens_before_release": allocated_decode_tokens_before_release,
        "decode_owned_tokens_after_release": decode_owned_tokens_after_release,
        "pool_after_prompt_checkpoint": pool_after_prompt_checkpoint,
        "pool_after_decode_before_release": pool_after_decode_before_release,
        "pool_after_release": pool_after_release,
        "prompt_state_before_release": prompt_state_before_release,
        "prompt_state_after_release": prompt_state_after_release,
        "prior_node_before_match": prior_node_before_match,
        "prior_prompt_node_id": prior_prompt_node_id,
        "prior_prompt_path_before_match": prior_prompt_path_before_match,
        "prior_pool_before_match": prior_pool_before_match,
        "pool_after_release": pool_snapshot(cache, allocator),
        "eviction_event_count": len(evictions),
    }


def run_condition(
    name: str,
    fixture: list[dict],
    full_capacity: int,
    swa_capacity: int,
    *,
    checkpoint_on_finish: bool,
):
    expected_budget = full_capacity * FULL_BYTES_PER_TOKEN + (
        swa_capacity * SWA_BYTES_PER_TOKEN
    )
    if expected_budget != KV_BUDGET_BYTES:
        raise AssertionError(
            f"cell KV budget {expected_budget} differs from frozen {KV_BUDGET_BYTES}"
        )
    cache, allocator = build_cache(full_capacity, swa_capacity)
    if cache.page_size != PAGE:
        raise AssertionError(f"actual page size is {cache.page_size}, expected {PAGE}")
    if cache.components[ComponentType.SWA].slot.window != WINDOW:
        raise AssertionError(
            f"actual SWA slot window is {cache.components[ComponentType.SWA].slot.window}, expected {WINDOW}"
        )
    if dict(cache.window_lengths()).get("swa") != WINDOW:
        raise AssertionError(f"actual SWA retention is not {WINDOW}: {cache.window_lengths()}")
    if allocator._size_full != full_capacity or allocator._size_swa != swa_capacity:
        raise AssertionError(
            f"logical pool capacities differ: {allocator._size_full=}, {allocator._size_swa=}"
        )
    evictions: list[dict] = []
    accounting_context = {"item": fixture[0], "prior_items": []}
    _attach_accounting(cache, allocator, evictions, accounting_context)
    cache.tree_core.sanity_check([], [])
    observed = []
    first_failure = None
    previous_by_client: dict[int, dict] = {}
    for item in fixture:
        accounting_context["item"] = item
        accounting_context["prior_items"] = fixture[: item["send_position"]]
        before_events = len(evictions)
        prior = previous_by_client.get(item["client"])
        row = run_request(
            cache,
            allocator,
            item,
            evictions,
            prior_node_id=prior["match_node_id"] if prior else None,
            prior_prompt_node_id=prior["prompt_node_id"] if prior else None,
            checkpoint_on_finish=checkpoint_on_finish,
        )
        row["full_evicted_since_prior"] = sum(
            e["full_evicted"] for e in evictions[before_events:]
        )
        row["swa_evicted_since_prior"] = sum(
            sum(e["window_evicted"].values()) for e in evictions[before_events:]
        )
        row["evictions_during_request"] = evictions[before_events:]
        row["oracle_fraction"] = (
            row["joint_prefix_tokens"] / row["oracle_tokens"]
            if row["oracle_tokens"]
            else 1.0
        )
        row["same_client_oracle_fraction"] = (
            min(row["joint_prefix_tokens"], row["oracle_same_client_tokens"])
            / row["oracle_same_client_tokens"]
            if row["oracle_same_client_tokens"]
            else 1.0
        )
        if row["first_invalid"] and first_failure is None:
            row["prior_client_match"] = prior
            row["intervening_evictions"] = (
                evictions[prior["eviction_event_count"] : before_events]
                if prior
                else []
            )
            row["prior_node_after_intervening_sends"] = row[
                "prior_node_before_match"
            ]
            row["prior_node_before_intervening_sends"] = (
                prior["match_node_state"] if prior else None
            )
            row["prior_prompt_path_after_prior_release"] = (
                prior["prompt_path_state"] if prior else None
            )
            row["prior_prompt_path_after_intervening_sends"] = row[
                "prior_prompt_path_before_match"
            ]
            row["prior_pool_after_prior_request"] = (
                prior["pool_after_release"] if prior else None
            )
            row["pool_after_intervening_sends_before_match"] = (
                row["prior_pool_before_match"]
            )
            first_failure = row
        previous_by_client[item["client"]] = {
            "send_position": item["send_position"],
            "round": item["round"],
            "match_node_id": row["finish_node_id"],
            "match_node_state": row["finish_node"],
            "prompt_node_id": row["prompt_node_id"],
            "prompt_path_state": row["prompt_path_after_release"],
            "pool_after_release": row["pool_after_release"],
            "joint_prefix_tokens": row["joint_prefix_tokens"],
            "eviction_event_count": len(evictions),
        }
        observed.append(row)
    first_swa_reclaim = next(
        (
            event
            for event in evictions
            if sum(event.get("window_evicted", {}).values()) > 0
            and event.get("window_demand", {}).get("swa", 0) > 0
            and event.get("swa_shortfall", 0) > 0
        ),
        None,
    )
    if swa_capacity == SWA_PROD:
        if first_swa_reclaim is None:
            raise AssertionError("SWA-constrained run had no measured SWA shortfall/reclaim")
        demand = first_swa_reclaim["window_demand"]["swa"]
        expected_shortfall = max(
            0, demand - first_swa_reclaim["swa_available_before"]
        )
        actual_evicted = first_swa_reclaim["window_evicted"]["swa"]
        if first_swa_reclaim["swa_shortfall"] != expected_shortfall:
            raise AssertionError("SWA first-shortfall arithmetic does not reconcile")
        if actual_evicted < expected_shortfall:
            raise AssertionError("SWA eviction did not cover measured shortfall")
        if "retained_branch_occupancy_before_first_swa_shortfall" not in first_swa_reclaim:
            raise AssertionError("missing pre-reclaim Inspector branch occupancy snapshot")
    cache.tree_core.sanity_check([], [])
    per_round = []
    for round_id in range(ROUNDS):
        rows = [row for row in observed if row["round"] == round_id]
        oracle_same = sum(row["oracle_same_client_tokens"] for row in rows)
        oracle_cross = sum(row["oracle_cross_client_tokens"] for row in rows)
        oracle_union = sum(row["oracle_tokens"] for row in rows)
        joint = sum(row["joint_prefix_tokens"] for row in rows)
        per_round.append(
            {
                "round": round_id,
                "requests": len(rows),
                "oracle_same_client_tokens": oracle_same,
                "oracle_cross_client_tokens_non_additive": oracle_cross,
                "oracle_unique_union_tokens": oracle_union,
                "total_input_tokens": sum(row["prompt_len"] for row in rows),
                "full_hit_tokens": sum(row["full_hit_tokens"] for row in rows),
                "joint_reusable_tokens": joint,
                "joint_vs_unique_oracle_rate": joint / max(1, oracle_union),
                "joint_vs_input_rate": joint / max(
                    1, sum(row["prompt_len"] for row in rows)
                ),
                "accepted_match_swa_contiguous_valid_tokens": sum(
                    row["accepted_match_swa_contiguous_valid_tokens"]
                    for row in rows
                ),
                "full_hit_endpoint_swa_valid_tokens": sum(
                    row["full_hit_endpoint_swa_valid_tokens"] for row in rows
                ),
                "same_client_oracle_to_full_endpoint_swa_gap": sum(
                    max(
                        0,
                        min(row["oracle_same_client_tokens"], WINDOW)
                        - min(row["full_hit_endpoint_swa_valid_tokens"], WINDOW),
                    )
                    for row in rows
                ),
                "full_evicted_tokens": sum(
                    row["full_evicted_since_prior"] for row in rows
                ),
                "swa_evicted_tokens": sum(
                    row["swa_evicted_since_prior"] for row in rows
                ),
                "decode_owned_tokens_before_release": sum(
                    row["decode_owned_tokens_before_release"]
                    for row in rows
                    if not checkpoint_on_finish
                ),
                "decode_owned_tokens_after_release": sum(
                    row["decode_owned_tokens_after_release"]
                    for row in rows
                    if not checkpoint_on_finish
                ),
                "decode_pool_slots_returned_on_release_full": sum(
                    row["pool_after_release"]["full_available"]
                    - row["pool_after_decode_before_release"]["full_available"]
                    for row in rows
                    if not checkpoint_on_finish
                ),
                "decode_pool_slots_returned_on_release_swa": sum(
                    row["pool_after_release"]["swa_available"]
                    - row["pool_after_decode_before_release"]["swa_available"]
                    for row in rows
                    if not checkpoint_on_finish
                ),
            }
        )
    compact_request_fields = (
        "send_position",
        "client",
        "round",
        "prompt_len",
        "prompt_sha",
        "oracle_same_client_tokens",
        "oracle_cross_client_tokens",
        "oracle_tokens",
        "full_hit_tokens",
        "joint_prefix_tokens",
        "swa_contiguous_valid_tokens",
        "full_hit_endpoint_swa_valid_tokens",
        "full_evicted_since_prior",
        "swa_evicted_since_prior",
        "decode_owned_tokens_before_release",
        "allocated_decode_tokens_before_release",
        "decode_owned_tokens_after_release",
        "accepted_match_swa_contiguous_valid_tokens",
        "pool_after_decode_before_release",
        "pool_after_release",
        "same_client_oracle_fraction",
        "oracle_fraction",
    )
    compact_requests = [
        {key: row.get(key) for key in compact_request_fields}
        for row in observed
    ]
    summary = {
        "condition": name,
        "checkpoint_on_finish": checkpoint_on_finish,
        "full_capacity": full_capacity,
        "swa_capacity": swa_capacity,
        "full_bytes_per_token": FULL_BYTES_PER_TOKEN,
        "swa_bytes_per_token": SWA_BYTES_PER_TOKEN,
        "kv_budget_bytes": KV_BUDGET_BYTES,
        "actual_kv_bytes": expected_budget,
        "capacity_alignment_tokens": PAGE,
        "allocator_full_capacity": allocator._size_full,
        "allocator_swa_capacity": allocator._size_swa,
        "actual_window": cache.sliding_window_size,
        "actual_slot_window": cache.components[ComponentType.SWA].slot.window,
        "retained_windows": cache.window_lengths(),
        "request_count": len(observed),
        "oracle_same_client_tokens": sum(
            x["oracle_same_client_tokens"] for x in observed
        ),
        "oracle_cross_client_tokens_non_additive": sum(
            x["oracle_cross_client_tokens"] for x in observed
        ),
        "oracle_tokens": sum(x["oracle_tokens"] for x in observed),
        "total_input_tokens": sum(x["prompt_len"] for x in observed),
        "full_hit_tokens": sum(x["full_hit_tokens"] for x in observed),
        "joint_reusable_tokens": sum(x["joint_prefix_tokens"] for x in observed),
        "swa_contiguous_valid_tokens": sum(
            x["swa_contiguous_valid_tokens"] for x in observed
        ),
        "consensus_match_swa_contiguous_valid_tokens": sum(
            x["consensus_match_swa_contiguous_valid_tokens"] for x in observed
        ),
        "accepted_match_swa_contiguous_valid_tokens": sum(
            x["accepted_match_swa_contiguous_valid_tokens"] for x in observed
        ),
        "full_hit_endpoint_swa_valid_tokens": sum(
            x["full_hit_endpoint_swa_valid_tokens"] for x in observed
        ),
        "oracle_fraction": (
            sum(x["joint_prefix_tokens"] for x in observed)
            / max(1, sum(x["oracle_tokens"] for x in observed))
        ),
        "joint_vs_input_rate": sum(x["joint_prefix_tokens"] for x in observed)
        / max(1, sum(x["prompt_len"] for x in observed)),
        "full_evicted_tokens": sum(e["full_evicted"] for e in evictions),
        "swa_evicted_tokens": sum(
            sum(e["window_evicted"].values()) for e in evictions
        ),
        "retained_branch_occupancy_end": retained_prompt_generated_occupancy(
            cache, fixture
        ),
        "first_failure": first_failure,
        "first_capacity_shortfall": next(
            (
                e
                for e in evictions
                if e["full_shortfall"] > 0 or e["swa_shortfall"] > 0
            ),
            None,
        ),
        "first_full_capacity_shortfall": next(
            (e for e in evictions if e["full_shortfall"] > 0), None
        ),
        "first_swa_capacity_shortfall": next(
            (e for e in evictions if e["swa_shortfall"] > 0), None
        ),
        "first_swa_capacity_reclaim": first_swa_reclaim,
        "eviction_events": evictions,
        "requests": compact_requests,
        "per_round": per_round,
        "full_allocator_available_end": allocator.full_available_size(),
        "swa_allocator_available_end": allocator.swa_available_size(),
        "full_allocator_available_min_after_request": min(
            x["pool_after_release"]["full_available"] for x in observed
        ),
        "swa_allocator_available_min_after_request": min(
            x["pool_after_release"]["swa_available"] for x in observed
        ),
    }
    return summary


def summarize_reused_r1_d(fixture: list[dict], source: Path) -> dict:
    """Reconcile fixed-history/native-checkpoint A from immutable R1 D artifacts."""
    with source.open() as stream:
        r1 = json.load(stream)
    if r1.get("condition") != "D-full-1123829-swa-40960":
        raise AssertionError(f"unexpected R1 reuse condition: {r1.get('condition')}")
    old_rows = r1["requests"]
    if len(old_rows) != CLIENTS * ROUNDS:
        raise AssertionError(f"R1 D has {len(old_rows)} requests, expected 800")
    oracle_fixture = prepare_history_fixture(
        fixture, continuous_history=False, checkpoint_on_finish=True
    )
    oracle_by_send = {item["send_position"]: item for item in oracle_fixture}
    compact = []
    for old in old_rows:
        item = oracle_by_send[old["send_position"]]
        if old["prompt_sha"] != item["prompt_sha"]:
            raise AssertionError(
                f"R1 prompt hash differs at send {old['send_position']}: "
                f"{old['prompt_sha']} != {item['prompt_sha']}"
            )
        compact.append(
            {
                "send_position": old["send_position"],
                "client": old["client"],
                "round": old["round"],
                "prompt_len": old["prompt_len"],
                "prompt_sha": old["prompt_sha"],
                "oracle_same_client_tokens": item["oracle_same_client_tokens"],
                "oracle_cross_client_tokens": item["oracle_cross_client_tokens"],
                "oracle_tokens": item["oracle_tokens"],
                "full_hit_tokens": old["full_hit_tokens"],
                "joint_prefix_tokens": old["joint_prefix_tokens"],
                "swa_contiguous_valid_tokens": old[
                    "accepted_match_swa_contiguous_valid_tokens"
                ],
                "full_evicted_since_prior": old["full_evicted_since_prior"],
                "swa_evicted_since_prior": old["swa_evicted_since_prior"],
            }
        )
    per_round = []
    for round_id in range(ROUNDS):
        rows = [row for row in compact if row["round"] == round_id]
        oracle_same = sum(row["oracle_same_client_tokens"] for row in rows)
        oracle_cross = sum(row["oracle_cross_client_tokens"] for row in rows)
        oracle_union = sum(row["oracle_tokens"] for row in rows)
        joint = sum(row["joint_prefix_tokens"] for row in rows)
        per_round.append(
            {
                "round": round_id,
                "requests": len(rows),
                "oracle_same_client_tokens": oracle_same,
                "oracle_cross_client_tokens_non_additive": oracle_cross,
                "oracle_unique_union_tokens": oracle_union,
                "full_hit_tokens": sum(row["full_hit_tokens"] for row in rows),
                "joint_reusable_tokens": joint,
                "joint_vs_unique_oracle_rate": joint / max(1, oracle_union),
                "full_evicted_tokens": sum(
                    row["full_evicted_since_prior"] for row in rows
                ),
                "swa_evicted_tokens": sum(
                    row["swa_evicted_since_prior"] for row in rows
                ),
            }
        )
    first_failure = r1["first_failure"]
    if first_failure is not None:
        oracle_row = next(
            row
            for row in compact
            if row["send_position"] == first_failure["send_position"]
        )
        for key in (
            "oracle_same_client_tokens",
            "oracle_cross_client_tokens",
            "oracle_tokens",
        ):
            first_failure[key] = oracle_row[key]
        first_failure["oracle_fraction"] = (
            first_failure["joint_prefix_tokens"] / oracle_row["oracle_tokens"]
            if oracle_row["oracle_tokens"]
            else 1.0
        )
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "condition": "A-fixed-history-native-finished-reused-R1-D",
        "source": str(source),
        "source_sha256": digest.hexdigest(),
        "rerun": False,
        "checkpoint_on_finish": True,
        "full_capacity": FULL_PROD,
        "swa_capacity": SWA_PROD,
        "request_count": len(compact),
        "oracle_same_client_tokens": sum(
            row["oracle_same_client_tokens"] for row in compact
        ),
        "oracle_cross_client_tokens_non_additive": sum(
            row["oracle_cross_client_tokens"] for row in compact
        ),
        "oracle_tokens": sum(row["oracle_tokens"] for row in compact),
        "full_hit_tokens": r1["full_hit_tokens"],
        "joint_reusable_tokens": r1["joint_reusable_tokens"],
        "full_evicted_tokens": r1["full_evicted_tokens"],
        "swa_evicted_tokens": r1["swa_evicted_tokens"],
        "first_capacity_shortfall": r1["first_swa_capacity_reclaim"],
        "first_failure": first_failure,
        "per_round": per_round,
        "requests": compact,
    }


class T007DOracle(TestCase):
    def test_candidate_cache_uses_logical_capacities_with_minimal_cpu_tensors(self):
        for swa, full in ((51_200, 919_029), (52_480, 893_429)):
            cache, allocator = build_cache(full, swa)
            self.assertEqual(allocator._size_full, full)
            self.assertEqual(allocator._size_swa, swa)
            self.assertEqual(allocator.full_available_size(), full)
            self.assertEqual(allocator.swa_available_size(), swa)
            self.assertEqual(cache.page_size, PAGE)
            self.assertEqual(cache.components[ComponentType.SWA].slot.window, WINDOW)
            self.assertEqual(dict(cache.window_lengths()), {"swa": WINDOW})
            cache.tree_core.sanity_check([], [])

    def test_equal_fp8_kv_budget_capacity_pairs_are_page_aligned(self):
        geometry = model_kv_geometry()
        self.assertEqual(geometry["full_layers"], 8)
        self.assertEqual(geometry["swa_layers"], 40)
        self.assertEqual(geometry["full_bytes_per_token"], FULL_BYTES_PER_TOKEN)
        self.assertEqual(geometry["swa_bytes_per_token"], SWA_BYTES_PER_TOKEN)
        self.assertEqual(FULL_BYTES_PER_TOKEN, 8_192)
        self.assertEqual(SWA_BYTES_PER_TOKEN, 163_840)
        self.assertEqual(CAPACITY_CANDIDATES["swa-51200"], 919_029)
        self.assertEqual(CAPACITY_CANDIDATES["swa-52480"], 893_429)
        for swa, full in ((51_200, 919_029), (52_480, 893_429)):
            self.assertEqual(
                full * FULL_BYTES_PER_TOKEN + swa * SWA_BYTES_PER_TOKEN,
                KV_BUDGET_BYTES,
            )
            self.assertEqual(full % PAGE, 0)
            self.assertEqual(swa % PAGE, 0)

    def test_parameterized_real_cache_keeps_production_logical_capacities(self):
        cache, allocator = build_cache(FULL_PROD, SWA_PROD)
        self.assertEqual(cache.page_size, PAGE)
        self.assertEqual(cache.components[ComponentType.SWA].slot.window, WINDOW)
        self.assertEqual(dict(cache.window_lengths()), {"swa": WINDOW})
        self.assertEqual(allocator._size_full, FULL_PROD)
        self.assertEqual(allocator._size_swa, SWA_PROD)
        self.assertEqual(cache.req_to_token_pool.size, CLIENTS)
        self.assertEqual(cache.req_to_token_pool.available_size(), CLIENTS)
        self.assertEqual(cache.req_to_token_pool._alloc_size, CLIENTS + 1)
        self.assertEqual(cache.req_to_token_pool.req_to_token.shape, (CLIENTS + 1, 32768))

    def test_m06_generated_fixture_hashes_match_all_800_records(self):
        fixture, _ = build_fixture()
        self.assertEqual(len(fixture), CLIENTS * ROUNDS)
        by_client_round = {(x["client"], x["round"]): x for x in fixture}
        for client in range(CLIENTS):
            for round_id in range(ROUNDS - 1):
                current = by_client_round[client, round_id]
                following = by_client_round[client, round_id + 1]
                self.assertEqual(
                    current["fixed_history_output"],
                    following["prompt"][
                        len(current["prompt"]):len(current["prompt"]) + OUTPUT_LEN
                    ],
                )
        self.assertEqual(
            sum(row["cache_output_differs_from_fixed_history"] for row in fixture),
            CLIENTS * ROUNDS,
        )
        self.assertEqual(
            {client: sum(x["client"] == client for x in fixture) for client in range(CLIENTS)},
            {client: ROUNDS for client in range(CLIENTS)},
        )

    def test_two_round_generated_history_exact_oracle(self):
        P = list(range(10_000, 11_024))
        Y = list(range(40_000, 40_256))
        Y_prime = list(range(50_000, 50_256))
        Q = list(range(20_000, 21_024))
        expected_committed = len(P) + len(Y) - 1
        outcomes = {}
        for branch, second_output in (("A", Y), ("B", Y_prime)):
            cache, allocator = build_cache(8192, 4096)
            no_evictions = []
            first = {
                "client": 0,
                "round": 0,
                "send_position": 0,
                "prompt": P,
                "output": Y,
                "prompt_sha": _token_hash(P),
                "oracle_tokens": 0,
            }
            run_request(cache, allocator, first, no_evictions)
            second_prompt = P + second_output + Q
            expected_full = (
                expected_committed if branch == "A" else len(P)
            )
            expected_joint = expected_full
            second = {
                "client": 0,
                "round": 1,
                "send_position": 1,
                "prompt": second_prompt,
                "output": [70_000],
                "prompt_sha": _token_hash(second_prompt),
                "oracle_tokens": expected_joint,
            }
            row = run_request(cache, allocator, second, no_evictions)
            self.assertEqual(row["full_hit_tokens"], expected_full)
            self.assertEqual(row["joint_prefix_tokens"], expected_joint)
            self.assertEqual(row["prefix_len_after_req_init"], expected_joint)
            protected = row["first_suffix_protection"]
            self.assertIsNotNone(protected)
            self.assertEqual(protected["prefix_len_after_req_init"], expected_joint)
            self.assertGreater(protected["full_lock_before_after"][0], 0)
            self.assertGreater(protected["swa_lock_before_after"][0], 0)
            self.assertTrue(protected["full_slots_unchanged"])
            self.assertTrue(protected["swa_slots_unchanged"])
            self.assertTrue(row["lock_returned_after_release"])
            outcomes[branch] = {
                "full_expected": expected_full,
                "full_actual": row["full_hit_tokens"],
                "joint_expected": expected_joint,
                "joint_actual": row["joint_prefix_tokens"],
                "prefix_len_after_req_init": row["prefix_len_after_req_init"],
                "first_suffix_protection": protected,
                "reason": "Full and SWA values are both resident for the matched "
                "contiguous prefix; B diverges at Y[0], while A matches through "
                "the final forwarded output token. The last generated token has "
                "no KV because it was never forwarded.",
            }
            # run_request completes the native release/unlock path for both turns.
            cache.tree_core.sanity_check([], [])
        self.assertEqual(outcomes["A"]["full_actual"], 1279)
        self.assertEqual(outcomes["B"]["full_actual"], 1024)

    def test_continuous_history_oracle_is_previous_prompt_plus_255(self):
        prompt0 = list(range(10_000, 11_024))
        output0 = list(range(20_000, 20_256))
        question = list(range(30_000, 31_024))
        prompt1 = prompt0 + output0 + question
        fixed = [
            {
                "client": 0,
                "round": 0,
                "send_position": 0,
                "prompt": prompt0,
                "output": list(range(40_000, 40_256)),
                "fixed_history_output": output0,
            },
            {
                "client": 0,
                "round": 1,
                "send_position": 1,
                "prompt": prompt1,
                "output": list(range(50_000, 50_256)),
                "fixed_history_output": list(range(60_000, 60_256)),
            },
        ]
        prepared = prepare_history_fixture(
            fixed, continuous_history=True, checkpoint_on_finish=True
        )
        self.assertEqual(prepared[1]["oracle_same_client_tokens"], len(prompt0) + 255)
        self.assertEqual(prepared[1]["oracle_tokens"], len(prompt0) + 255)
        self.assertEqual(prepared[1]["output"], fixed[1]["fixed_history_output"])

    def test_prompt_only_oracle_tracks_fixed_or_continuous_history(self):
        prompt0 = list(range(10_000, 11_024))
        history_output = list(range(20_000, 20_256))
        prompt1 = prompt0 + history_output + list(range(30_000, 31_024))
        fixed = [
            {
                "client": 0,
                "round": 0,
                "send_position": 0,
                "prompt": prompt0,
                "output": list(range(40_000, 40_256)),
                "fixed_history_output": history_output,
            },
            {
                "client": 0,
                "round": 1,
                "send_position": 1,
                "prompt": prompt1,
                "output": list(range(50_000, 50_256)),
                "fixed_history_output": list(range(60_000, 60_256)),
            },
        ]
        fixed_prepared = prepare_history_fixture(
            fixed, continuous_history=False, checkpoint_on_finish=False
        )
        self.assertEqual(fixed_prepared[1]["oracle_same_client_tokens"], len(prompt0))
        self.assertNotEqual(fixed_prepared[0]["output"], history_output)
        continuous_prepared = prepare_history_fixture(
            fixed, continuous_history=True, checkpoint_on_finish=False
        )
        self.assertEqual(
            continuous_prepared[1]["oracle_same_client_tokens"], len(prompt0) + 255
        )

    def test_checkpoint_false_keeps_prompt_and_releases_decode_suffix(self):
        prompt = list(range(10_000, 11_024))
        generated = list(range(500_000, 500_256))
        cache, allocator = build_cache(8192, 4096)
        item = {
            "client": 0,
            "round": 0,
            "send_position": 0,
            "prompt": prompt,
            "output": generated,
            "prompt_sha": _token_hash(prompt),
            "oracle_tokens": 0,
        }
        row = run_request(cache, allocator, item, [], checkpoint_on_finish=False)
        self.assertTrue(row["lock_returned_after_release"])
        self.assertEqual(row["decode_owned_tokens_before_release"], OUTPUT_LEN - 1)
        self.assertEqual(row["allocated_decode_tokens_before_release"], OUTPUT_LEN - 1)
        self.assertEqual(row["decode_owned_tokens_after_release"], 0)
        self.assertEqual(row["prompt_state_after_release"]["full"], row["prompt_state_before_release"]["full"])
        self.assertEqual(row["prompt_state_after_release"]["swa"], row["prompt_state_before_release"]["swa"])
        self.assertGreaterEqual(
            row["pool_after_release"]["full_available"],
            row["pool_after_prompt_checkpoint"]["full_available"],
        )
        self.assertGreaterEqual(
            row["pool_after_release"]["swa_available"],
            row["pool_after_prompt_checkpoint"]["swa_available"],
        )
        self.assertEqual(inspector_full_prefix_len(cache, prompt), len(prompt))
        self.assertEqual(
            inspector_full_prefix_len(cache, prompt + generated[:-1]), len(prompt)
        )
        self.assertEqual(cache.req_to_token_pool.available_size(), CLIENTS)
        cache.tree_core.sanity_check([], [])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--oracle-only", action="store_true")
    parser.add_argument("--cell", choices=("fixed-51200", "continuous-51200", "fixed-52480", "continuous-52480"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    fixture, send_order = build_fixture()
    cell = args.cell
    if cell is None and not args.oracle_only:
        parser.error("--cell is required unless --oracle-only is set")
    swa_capacity = 51_200 if cell and cell.endswith("51200") else 52_480
    full_capacity = CAPACITY_CANDIDATES[f"swa-{swa_capacity}"]
    continuous_history = bool(cell and cell.startswith("continuous"))
    fixture_check = {
        "m06_hash_file": str(M06_HASHES),
        "m06_records": len(send_order),
        "matched_records": len(fixture),
        "per_client_counts": {
            str(i): sum(row["client"] == i for row in fixture)
            for i in range(CLIENTS)
        },
        "client_prompt_history": "M06 fixed_history_tokens RNG stream; used solely to reproduce prompt IDs and hashes",
        "cache_generation": "deterministic simulated output, not captured real model generations",
        "fixed_history_output": "selected as the cache output in continuous-history cell",
        "cache_output_differs_from_fixed_history_count": sum(
            row["cache_output_differs_from_fixed_history"] for row in fixture
        ),
        "send_order": "M06 C-8 L1 hashes.jsonl global send sequence",
        "model_kv_geometry": model_kv_geometry(),
    }
    (args.out / "fixture-check.json").write_text(
        json.dumps(fixture_check, indent=2) + "\n"
    )
    if args.oracle_only:
        return
    cell_fixture = prepare_history_fixture(
        fixture,
        continuous_history=continuous_history,
        checkpoint_on_finish=True,
    )
    summary = run_condition(
        f"{cell}-native-finished",
        cell_fixture,
        full_capacity,
        swa_capacity,
        checkpoint_on_finish=True,
    )
    summary.update(
        {
            "cell": cell,
            "full_bytes_per_token": FULL_BYTES_PER_TOKEN,
            "swa_bytes_per_token": SWA_BYTES_PER_TOKEN,
            "kv_budget_bytes": KV_BUDGET_BYTES,
            "actual_kv_bytes": full_capacity * FULL_BYTES_PER_TOKEN
            + swa_capacity * SWA_BYTES_PER_TOKEN,
            "capacity_alignment_tokens": PAGE,
            "history_mode": "continuous" if continuous_history else "fixed",
            "generation_history_source": "deterministic simulation using fixed_history_output"
            if continuous_history
            else "deterministic simulation divergent from fixed prompt history",
            "fixture_check": fixture_check,
        }
    )
    target = args.out / f"{cell}.json"
    target.write_text(json.dumps(summary, indent=2) + "\n")
    (args.out / "summary.json").write_text(json.dumps([summary], indent=2) + "\n")


if __name__ == "__main__":
    main()
