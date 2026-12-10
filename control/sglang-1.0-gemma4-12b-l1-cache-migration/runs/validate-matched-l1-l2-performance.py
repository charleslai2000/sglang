#!/usr/bin/env python3
"""Validate a saved matched official L1/L1+L2 run and write its pair summary."""

import json
import sys
from pathlib import Path


root = Path(sys.argv[1]).resolve()
fields = (
    "max_total_tokens",
    "token_capacity",
    "token_capacity_swa",
    "token_capacity_window",
    "max_running_requests",
    "chunked_prefill_size",
    "kv_cache_dtype",
    "cuda_graph_backend_decode",
    "cuda_graph_max_bs_decode",
    "context_length",
    "mem_fraction_static",
    "swa_full_tokens_ratio",
)


def load(relative_path):
    return json.loads((root / relative_path).read_text())


def require(condition, message):
    if not condition:
        raise SystemExit(message)


for arm in ("l1", "l1-l2"):
    require(
        (root / arm / "status.txt").read_text().strip() == "DONE",
        f"{arm} arm is not DONE",
    )
    require(
        (root / arm / "cleanup-status.txt").read_text().strip() == "port_closed",
        f"{arm} service cleanup was not confirmed",
    )
    require(
        not (root / arm / "port-after.txt").read_text().strip(),
        f"{arm} port remains open",
    )
    require(
        not (root / arm / "processes-after.txt").read_text().strip(),
        f"{arm} process remains",
    )

l1 = load("l1/server-capacity.json")
l2 = load("l1-l2/server-capacity.json")
for arm, info in (("l1", l1), ("l1-l2", l2)):
    require(
        info.get("token_capacity") == 1_123_829, f"{arm} Full device capacity mismatch"
    )
    require(
        info.get("token_capacity_swa") == 40_960, f"{arm} SWA device capacity mismatch"
    )
    require(
        info.get("hicache_storage_backend") is None,
        f"{arm} unexpectedly has an L3 backend",
    )
require(
    l1.get("enable_hierarchical_cache") is False, "L1 arm unexpectedly enabled HiCache"
)
require(l2.get("enable_hierarchical_cache") is True, "L1+L2 arm did not enable HiCache")
require(l2.get("hicache_ratio") is not None, "L1+L2 resolved ratio is missing")
require(
    l2.get(
        "hicache_requested_default_ratio",
        l2.get("hicache_auto_sizing", {}).get("requested_ratio"),
    )
    == 2.0,
    "L1+L2 requested ratio is not the default",
)
for name, device_key in (("full", "token_capacity"), ("swa", "token_capacity_swa")):
    device = l2[device_key]
    host = l2.get(f"host_capacity_{name}")
    require(
        isinstance(host, int) and host > 0, f"L1+L2 {name} Host capacity is missing"
    )
    require(
        abs(host / device - l2["hicache_ratio"]) <= 0.01,
        f"L1+L2 {name} Host/device ratio mismatch",
    )
require(
    l2.get("hicache_storage_backend") is None,
    "L1+L2 L3 storage backend is not disabled",
)

config_diff = {
    key: {"l1": l1.get(key), "l1_l2": l2.get(key)}
    for key in fields
    if l1.get(key) != l2.get(key)
}
require(not config_diff, f"device/server compute config differs: {config_diff}")

ra = load("l1/benchmark-summary.json")
rb = load("l1-l2/benchmark-summary.json")
required_result_fields = (
    "latency",
    "input_throughput",
    "output_throughput",
    "overall_throughput",
    "total_output_tokens",
    "num_early_stopped",
    "completed_output_tokens",
    "early_stopped_requests",
)
for arm, result in (("l1", ra), ("l1-l2", rb)):
    require(
        result.get("result_count") == 1,
        f"{arm} must contain one official benchmark result",
    )
    require(result.get("batch_size") == 32, f"{arm} batch size mismatch")
    require(result.get("input_len") == 1024, f"{arm} input length mismatch")
    require(result.get("output_len") == 128, f"{arm} output length mismatch")
    require(
        all(
            isinstance(result.get(key), (int, float)) for key in required_result_fields
        ),
        f"{arm} benchmark summary is missing official result fields",
    )
    require(
        result["total_output_tokens"] == result["completed_output_tokens"],
        f"{arm} official/synthetic output token fields differ",
    )
    require(
        result["num_early_stopped"] == result["early_stopped_requests"],
        f"{arm} official/synthetic early-stop fields differ",
    )
    require(
        0 < result["total_output_tokens"] <= 32 * 128,
        f"{arm} output-token total is invalid",
    )
    require(
        0 <= result["num_early_stopped"] <= 32, f"{arm} early-stop count is invalid"
    )
require(
    ra["total_output_tokens"] == rb["total_output_tokens"],
    "official total_output_tokens differ across arms",
)
require(
    ra["num_early_stopped"] == rb["num_early_stopped"],
    "official num_early_stopped differ across arms",
)

l1_fixture = load("l1/fixture-comparison.json")
fixture = load("l1-l2/fixture-comparison.json")
require(l1_fixture.get("identical") is True, "L1 fixture self-check failed")
require(fixture.get("identical") is True, "L1 and L1+L2 official input fixtures differ")
require(
    ra.get("fixture_sha256") == rb.get("fixture_sha256"),
    "benchmark fixture digests differ",
)
identity = load("l1-l2/rust-extension-identity.json")
require(
    all(
        identity.get(key)
        for key in (
            "module_file",
            "binary_sha256",
            "source_fingerprint",
            "torch_version",
        )
    ),
    "L1+L2 Rust extension identity is incomplete",
)

metrics = (
    "latency",
    "input_throughput",
    "output_throughput",
    "overall_throughput",
    "last_ttft",
    "last_gen_throughput",
    "steady_state_output_throughput",
    "cache_hit_rate",
)
summary = {
    "matched_server_fields": fields,
    "server_config_differences": config_diff,
    "fixture_identical": True,
    "fixture_sha256": ra["fixture_sha256"],
    "l1": ra,
    "l1_l2": rb,
    "l2_device_capacities_matched": {
        key: l1.get(key) == l2.get(key)
        for key in ("token_capacity", "token_capacity_swa", "token_capacity_window")
    },
    "l2_host_capacity": {
        "full": l2["host_capacity_full"],
        "swa": l2["host_capacity_swa"],
        "effective_ratio": l2["hicache_ratio"],
        "requested_default_ratio": l2.get(
            "hicache_requested_default_ratio",
            l2.get("hicache_auto_sizing", {}).get("requested_ratio"),
        ),
        "storage_backend": l2["hicache_storage_backend"],
    },
    "deltas": {
        key: rb[key] - ra[key]
        for key in metrics
        if isinstance(ra.get(key), (int, float))
        and isinstance(rb.get(key), (int, float))
    },
    "paired_output_acceptance": {
        "output_tokens_match": ra["total_output_tokens"] == rb["total_output_tokens"],
        "early_stop_counts_match": ra["num_early_stopped"] == rb["num_early_stopped"],
        "l1_completed_output_tokens": ra["total_output_tokens"],
        "l1_l2_completed_output_tokens": rb["total_output_tokens"],
        "l1_early_stopped_requests": ra["num_early_stopped"],
        "l1_l2_early_stopped_requests": rb["num_early_stopped"],
    },
}
(root / "paired-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(f"paired acceptance validated: {root}")
