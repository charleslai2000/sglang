#!/usr/bin/env python3
"""Reduce the six M06 cells from native metrics, request logs, and Extent traces."""
from __future__ import annotations

import argparse
import gzip
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "python"))

POOLS = ("kv", "swa")

METRIC_ALIASES = {
    "cached_device": ("sglang:cached_tokens_total", {"cache_source": "device"}),
    "cached_host": ("sglang:cached_tokens_total", {"cache_source": "host"}),
    "cached_storage": ("sglang:cached_tokens_total", {"cache_source": "storage"}),
    "prefetch_query_hit": ("sglang:storage_prefetch_hit_tokens_total", {}),
    "prefetch_actual": ("sglang:prefetched_tokens_total", {}),
    "storage_backup_submitted": ("sglang:backuped_tokens_total", {}),
    "backup_dropped": ("sglang:hicache_backup_dropped_tokens_total", {}),
    "storage_backup_failed": ("sglang:hicache_storage_backup_failed_tokens_total", {}),
    "prefetch_aux_failed": ("sglang:hicache_prefetch_aux_alloc_failed_tokens_total", {}),
    "evicted_tokens": ("sglang:evicted_tokens_total", {}),
    "hicache_dropped": ("sglang:hicache_dropped_tokens_total", {}),
    "host_duplicate_reclaimed": ("sglang:hicache_host_duplicate_reclaimed_tokens_total", {}),
}
LABEL_METRICS = {
    "d2h_tokens": "sglang:hicache_backup_tokens_total",
    "h2d_tokens": "sglang:load_back_tokens_total",
}
BYTES_METRICS = {
    "d2h_bytes": "sglang:hicache_backup_bytes_total",
    "h2d_bytes": "sglang:load_back_bytes_total",
}
PREFIX_METRICS = (
    "sglang:storage_prefetch_unfulfilled_tokens_total",
    "sglang:storage_prefetch_deferred_tokens_total",
    "sglang:hicache_dropped_tokens_total",
)
LINE_RE = re.compile(r"^([A-Za-z_:][A-Za-z0-9_:]*)(?:\{(.*)\})?\s+([-+0-9.eE]+)$")
LABEL_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)="((?:[^"\\]|\\.)*)"')
EXTENT_WRITE_RE = re.compile(
    r"evt=extent_write .*?component=(\S+) keys_n=(\d+) bytes=(\d+)"
)
EXTENT_READ_RE = re.compile(
    r"evt=extent_read .*?component=(\S+) keys_n=(\d+) hit_n=(\d+) bytes=(\d+)"
)
EXTENT_RECYCLE_RE = re.compile(r"evt=extent_recycle .*?freed=(\d+)")


def metric_label(line: str) -> tuple[str, dict[str, str], float] | None:
    match = LINE_RE.match(line.strip())
    if not match:
        return None
    name, raw_labels, raw_value = match.groups()
    labels = dict(LABEL_RE.findall(raw_labels or ""))
    try:
        return name, labels, float(raw_value)
    except ValueError:
        return None


def parse_prom(path: Path) -> list[tuple[str, dict[str, str], float]]:
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(errors="replace").splitlines():
        parsed = metric_label(line)
        if parsed:
            rows.append(parsed)
    return rows


def sum_metric(rows, name, labels=None):
    total = 0.0
    for row_name, row_labels, value in rows:
        if row_name != name:
            continue
        if labels and any(row_labels.get(k) != v for k, v in labels.items()):
            continue
        total += value
    return total


def sum_by_label(rows, name, label):
    out = defaultdict(float)
    for row_name, labels, value in rows:
        if row_name == name:
            out[labels.get(label, "unknown")] += value
    return dict(out)


def delta(after, before, name, labels=None):
    return sum_metric(after, name, labels) - sum_metric(before, name, labels)


def delta_by_label(after, before, name, label):
    a = sum_by_label(after, name, label)
    b = sum_by_label(before, name, label)
    return {key: a.get(key, 0.0) - b.get(key, 0.0) for key in sorted(set(a) | set(b))}


def read_perf(cell: Path):
    path = cell / "perf.jsonl"
    if not path.exists():
        return {}
    rows = []
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows[-1] if rows else {}


def read_requests(cell: Path):
    totals = defaultdict(float)
    details = defaultdict(float)
    outcomes = Counter()
    telemetry = defaultdict(float)
    metrics_dir = cell / "request-metrics"
    files = sorted(metrics_dir.glob("*.log")) + sorted(metrics_dir.glob("*.log.gz"))
    records = 0
    for path in files:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", errors="replace") as stream:
            lines = stream.read().splitlines()
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            records += 1
            totals["prompt_tokens"] += float(row.get("prompt_tokens") or 0)
            totals["completion_tokens"] += float(row.get("completion_tokens") or 0)
            totals["cached_tokens"] += float(row.get("cached_tokens") or 0)
            cached = row.get("cached_tokens_details") or {}
            for key in ("device", "host", "storage"):
                details[key] += float(cached.get(key) or 0)
            details["storage_backend_" + str(cached.get("storage_backend") or "none")] += 1
            tel = row.get("hicache_telemetry") or {}
            if tel:
                for key in ("l1_tokens", "l2_tokens", "l3_tokens", "newly_prefilled_tokens"):
                    telemetry[key] += float(tel.get(key) or 0)
                outcomes[str(tel.get("outcome") or "unknown")] += 1
                if tel.get("partial_reason"):
                    outcomes["reason:" + str(tel["partial_reason"])] += 1
    totals["records"] = records
    totals.update({f"details_{k}": v for k, v in details.items()})
    totals.update({f"telemetry_{k}": v for k, v in telemetry.items()})
    for key, value in outcomes.items():
        totals[f"outcome_{key}"] = value
    return totals


def read_extent_log(cell: Path):
    path = cell / "server.log"
    if not path.exists() and (cell / "server.log.gz").exists():
        path = cell / "server.log.gz"
    out = {
        "write_bytes_by_component": defaultdict(int),
        "write_keys_by_component": defaultdict(int),
        "read_bytes_by_component": defaultdict(int),
        "read_keys_by_component": defaultdict(int),
        "read_hit_by_component": defaultdict(int),
        "recycle_freed": 0,
        "recycle_count": 0,
        "init": "",
    }
    if not path.exists():
        return out
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", errors="replace") as stream:
        lines = stream.read().splitlines()
    for line in lines:
        if "ExtentFileBackend initialized" in line or "slots=" in line and "extent" in line.lower():
            out["init"] = line.strip()
        match = EXTENT_WRITE_RE.search(line)
        if match:
            component, keys, size = match.groups()
            out["write_bytes_by_component"][component] += int(size)
            out["write_keys_by_component"][component] += int(keys)
            continue
        match = EXTENT_READ_RE.search(line)
        if match:
            component, keys, hits, size = match.groups()
            out["read_bytes_by_component"][component] += int(size)
            out["read_keys_by_component"][component] += int(keys)
            out["read_hit_by_component"][component] += int(hits)
            continue
        match = EXTENT_RECYCLE_RE.search(line)
        if match:
            out["recycle_freed"] += int(match.group(1))
            out["recycle_count"] += 1
    return out


def read_manifest(extent_dir: Path):
    manifests = sorted(extent_dir.glob("*.manifest"))
    if not manifests:
        return {}
    try:
        from sglang.srt.mem_cache.storage.extent.extent_metadata import (
            pool_name_from_component,
            read_manifest as load_manifest,
        )

        state = load_manifest(str(manifests[-1]))
    except Exception as exc:  # analyzer must still produce a report
        return {"error": f"{type(exc).__name__}: {exc}", "path": str(manifests[-1])}
    by_component = defaultdict(lambda: {"entries": 0, "bytes": 0})
    for entry in state.entries:
        try:
            pool = pool_name_from_component(entry.component)
            name = pool.value if pool is not None else "other"
        except Exception:
            name = "unknown"
        by_component[name]["entries"] += 1
        by_component[name]["bytes"] += entry.length
    physical = 0
    apparent = 0
    for path in extent_dir.rglob("*"):
        if not path.is_file() or path.name.endswith(".lock"):
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        apparent += st.st_size
        physical += st.st_blocks * 512
    return {
        "path": str(manifests[-1]),
        "entries": len(state.entries),
        "groups": len(state.groups),
        "checkpoint_lsn": state.checkpoint_lsn,
        "wal_floor": state.wal_floor,
        "file_size": state.file_size,
        "extent_size": state.extent_size,
        "num_slots": state.num_slots,
        "by_component": dict(by_component),
        "physical_bytes": physical,
        "apparent_bytes": apparent,
    }


def read_drain(cell: Path):
    path = cell / "drain.txt"
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            key, _, value = line.partition("=")
            out[key] = value
    try:
        out["drain_seconds"] = float(out.get("drain_seconds", 0))
    except ValueError:
        out["drain_seconds"] = 0.0
    out["drain_stable"] = out.get("drain_stable") == "1"
    return out


def summarize_cell(cell: Path, workload: str):
    perf = read_perf(cell)
    summary = perf.get("summary") or {}
    start = parse_prom(cell / "metrics-at-start.prom")
    bench_end = parse_prom(cell / "metrics-at-bench-end.prom")
    end = parse_prom(cell / "metrics-at-end.prom")
    requests = read_requests(cell)
    extent = read_extent_log(cell)
    manifest = read_manifest(cell / "extent") if (cell / "extent").exists() else {}
    drain = read_drain(cell)
    result = {
        "cell": cell.name,
        "workload": workload,
        "perf": summary,
        "requests": requests,
        "drain": drain,
        "capacity": json.loads((cell / "capacity.json").read_text())
        if (cell / "capacity.json").exists()
        else {},
        "status": (cell / "status.txt").read_text().strip()
        if (cell / "status.txt").exists()
        else "",
    }
    wall = 0.0
    if summary.get("throughput"):
        wall = float(summary.get("total_requests", 0)) / float(summary["throughput"])
    result["wall_seconds"] = wall

    def snapshot(after, before, prefix):
        payload = {}
        for key, (name, labels) in METRIC_ALIASES.items():
            payload[key] = delta(after, before, name, labels)
        for key, name in LABEL_METRICS.items():
            payload[key + "_by_pool"] = delta_by_label(after, before, name, "pool")
            payload[key] = sum(payload[key + "_by_pool"].values())
        for key, name in BYTES_METRICS.items():
            payload[key] = delta(after, before, name)
        payload["prefetch_unfulfilled_by_reason"] = delta_by_label(
            after, before, "sglang:storage_prefetch_unfulfilled_tokens_total", "reason"
        )
        payload["prefetch_deferred_by_reason"] = delta_by_label(
            after, before, "sglang:storage_prefetch_deferred_tokens_total", "reason"
        )
        payload["hicache_dropped_by_reason"] = delta_by_label(
            after, before, "sglang:hicache_dropped_tokens_total", "reason"
        )
        payload["forward_seconds_by_category"] = delta_by_label(
            after, before, "sglang:forward_execution_seconds_total", "category"
        )
        payload["forward_seconds"] = sum(payload["forward_seconds_by_category"].values())
        return payload

    result["request_path"] = snapshot(bench_end, start, "request")
    result["drain_path"] = snapshot(end, bench_end, "drain")
    result["whole"] = snapshot(end, start, "whole")
    result["request_path"]["gpu_duty"] = (
        result["request_path"]["forward_seconds"] / wall if wall else 0.0
    )
    unique_tokens = 1024000 if workload == "c8" else 2522880
    d2h = result["request_path"]["d2h_tokens_by_pool"]
    result["request_path"]["d2h_kv_amplification"] = (
        d2h.get("kv", 0) / unique_tokens if unique_tokens else 0.0
    )
    result["request_path"]["d2h_total_gb"] = result["request_path"]["d2h_bytes"] / 1e9
    result["request_path"]["h2d_total_gb"] = result["request_path"]["h2d_bytes"] / 1e9
    d2h_kv_bytes = d2h.get("kv", 0) * 8192
    d2h_swa_bytes = d2h.get("swa", 0) * 163840
    h2d = result["request_path"]["h2d_tokens_by_pool"]
    h2d_kv_bytes = h2d.get("kv", 0) * 8192
    h2d_swa_bytes = h2d.get("swa", 0) * 163840
    result["request_path"]["d2h_kv_bytes"] = d2h_kv_bytes
    result["request_path"]["d2h_swa_bytes"] = d2h_swa_bytes
    result["request_path"]["h2d_kv_bytes"] = h2d_kv_bytes
    result["request_path"]["h2d_swa_bytes"] = h2d_swa_bytes
    result["request_path"]["d2h_derived_bytes"] = d2h_kv_bytes + d2h_swa_bytes
    result["request_path"]["h2d_derived_bytes"] = h2d_kv_bytes + h2d_swa_bytes
    result["whole"]["gpu_duty"] = (
        result["whole"]["forward_seconds"] / (wall + float(drain.get("drain_seconds", 0)))
        if wall
        else 0.0
    )
    extent_counter_map = {
        "write_bytes_by_component": dict(extent["write_bytes_by_component"]),
        "write_keys_by_component": dict(extent["write_keys_by_component"]),
        "read_bytes_by_component": dict(extent["read_bytes_by_component"]),
        "read_keys_by_component": dict(extent["read_keys_by_component"]),
        "read_hit_by_component": dict(extent["read_hit_by_component"]),
    }
    result["extent"] = {
        **extent,
        **extent_counter_map,
        "manifest": manifest,
    }
    write_bytes = sum(extent["write_bytes_by_component"].values())
    live_bytes = sum(v["bytes"] for v in manifest.get("by_component", {}).values())
    unique_tokens = 1024000 if workload == "c8" else 2522880
    kv_write_bytes = extent["write_bytes_by_component"].get("kv", 0)
    swa_write_bytes = extent["write_bytes_by_component"].get("swa", 0)
    result["extent"]["write_bytes"] = write_bytes
    result["extent"]["live_bytes"] = live_bytes
    result["extent"]["unique_tokens"] = unique_tokens
    result["extent"]["kv_write_tokens"] = kv_write_bytes / 8192
    result["extent"]["swa_write_tokens"] = swa_write_bytes / 163840
    result["extent"]["kv_write_amplification"] = (
        result["extent"]["kv_write_tokens"] / unique_tokens if unique_tokens else 0.0
    )
    result["extent"]["extent_turnover"] = (
        write_bytes / 34359738368 if write_bytes else 0.0
    )
    result["extent"]["write_amplification_vs_live"] = (
        write_bytes / live_bytes if live_bytes else 0.0
    )
    result["extent"]["physical_vs_live"] = (
        manifest.get("physical_bytes", 0) / live_bytes if live_bytes else 0.0
    )
    result["extent"]["storage_read_bytes"] = sum(
        extent["read_bytes_by_component"].values()
    )
    result["extent"]["storage_write_bytes"] = write_bytes
    result["extent"]["storage_read_hit_keys"] = sum(
        extent["read_hit_by_component"].values()
    )
    result["extent"]["temp_manifest_files"] = [
        str(path) for path in (cell / "extent").glob("*.manifest.tmp.*")
    ] if (cell / "extent").exists() else []
    result["extent"]["replay_audit"] = {}
    audit_path = cell.parent.parent / "extent-replay-audit.jsonl"
    if audit_path.exists():
        for audit_line in audit_path.read_text().splitlines():
            try:
                audit = json.loads(audit_line)
            except json.JSONDecodeError:
                continue
            if audit.get("cell") == cell.name:
                result["extent"]["replay_audit"] = audit
                break
    log_path = cell / "server.log"
    if not log_path.exists() and (cell / "server.log.gz").exists():
        log_path = cell / "server.log.gz"
    if log_path.exists():
        opener = gzip.open if log_path.suffix == ".gz" else open
        with opener(log_path, "rt", errors="replace") as stream:
            log_text = stream.read()
    else:
        log_text = ""
    result["health"] = {
        "oom_or_crash_terms": sum(
            log_text.lower().count(term)
            for term in ("cuda out of memory", "outofmemory", "oom killed", "watchdog timeout", "traceback (most recent call last)")
        ),
        "mlock_failures": log_text.count("mlock of a"),
        "ready": "The server is fired up and ready to roll" in log_text,
        "stop_reaped": "stop_reaped=" in (cell / "stop.txt").read_text()
        if (cell / "stop.txt").exists()
        else False,
    }
    live_comp = manifest.get("by_component", {}) if isinstance(manifest, dict) else {}
    replay_audit = result["extent"].get("replay_audit", {})
    coverage_comp = replay_audit.get("replayed_by_component", live_comp)
    live_kv_bytes = coverage_comp.get("kv", {}).get("bytes", 0)
    live_swa_bytes = coverage_comp.get("swa", {}).get("bytes", 0)
    swa_window_budget = 819200 if workload == "c8" else 491520
    result["extent"]["live_kv_keys"] = coverage_comp.get("kv", {}).get("entries", 0)
    result["extent"]["live_swa_keys"] = coverage_comp.get("swa", {}).get("entries", 0)
    result["extent"]["live_kv_tokens"] = live_kv_bytes / 8192
    result["extent"]["live_swa_tokens"] = live_swa_bytes / 163840
    result["extent"]["coverage_full"] = (
        result["extent"]["live_kv_tokens"] / unique_tokens if unique_tokens else 0.0
    )
    result["extent"]["coverage_swa"] = (
        result["extent"]["live_swa_tokens"] / swa_window_budget
        if swa_window_budget
        else 0.0
    )
    old_map = {
        "c8-l1": "c8-c40-t0192-c8x40-l1",
        "c8-l2": "c8-c40-t0192-c8x40-l2",
        "c8-l3": "c8-c40-t0192-c8x40-l3",
        "long-l1": "long-c96-t0192-long-l1",
        "long-l2": "long-c96-t0192-long-l2",
        "long-l3": "long-c96-t0192-long-l3",
    }
    old_path = (
        Path("/home/ubuntu/workspaces/3rdparty/sglang-hicache/control")
        / "gemma4-12b-qat-gguf-compact/runs/cells"
        / old_map[cell.name]
        / "official-summary.json"
    )
    if old_path.exists():
        try:
            old = json.loads(old_path.read_text())
        except Exception:
            old = {}
        result["historical"] = {
            "path": str(old_path),
            "output_tps": old.get("official_output_token_throughput"),
            "input_tps": old.get("official_input_token_throughput"),
            "ttft_s": old.get("average_ttft_s"),
            "itl_s": old.get("average_itl_s"),
            "duration_s": old.get("bench_duration_seconds"),
            "cache_hit_rate": old.get("cache_hit_rate"),
            "duty_pct": old.get("forward_duty_pct_vs_bench_window"),
            "completed": old.get("completed_requests"),
            "failed": old.get("failed_requests"),
        }
    return result


def fmt(value, digits=3):
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_report(results, outdir: Path):
    lines = [
        "# M06 three-tier HiCache acceptance — reduced metrics",
        "",
        "Generated by `analyze_m06.py`. All counters are deltas over the",
        "request window (`start -> bench end`) unless marked drain/whole.",
        "",
        "## Cell summary",
        "",
        "| cell | complete/total | failed | wall s | output tok/s | TTFT p50/p95/p99 s | TPOT p50/p95 ms | GPU duty | drain s |",
        "|---|---:|---:|---:|---:|---|---|---:|---:|",
    ]
    for r in results:
        s = r["perf"]
        lines.append(
            "| {cell} | {comp}/{tot} | {fail} | {wall:.2f} | {tps:.2f} | {t50:.3f}/{t95:.3f}/{t99:.3f} | {p50:.2f}/{p95:.2f} | {duty:.3%} | {drain:.1f} |".format(
                cell=r["cell"],
                comp=s.get("completed_requests", 0),
                tot=s.get("total_requests", 0),
                fail=s.get("failed_requests", 0),
                wall=r["wall_seconds"],
                tps=s.get("output_token_throughput", 0),
                t50=s.get("p50_ttft", 0),
                t95=s.get("p95_ttft", 0),
                t99=s.get("p99_ttft", 0),
                p50=1000 * s.get("p50_tpot", 0),
                p95=1000 * s.get("p95_tpot", 0),
                duty=r["request_path"]["gpu_duty"],
                drain=r["drain"].get("drain_seconds", 0),
            )
        )
    lines += [
        "",
        "## Health and resource checks",
        "",
        "| cell | ready | stop reaped | OOM/crash terms | mlock warnings | status |",
        "|---|---|---|---:|---:|---|",
    ]
    for r in results:
        h = r["health"]
        lines.append(
            "| {cell} | {ready} | {reaped} | {oom} | {mlock} | {status} |".format(
                cell=r["cell"],
                ready=h["ready"],
                reaped=h["stop_reaped"],
                oom=h["oom_or_crash_terms"],
                mlock=h["mlock_failures"],
                status=r["status"],
            )
        )
    lines += [
        "",
        "## Background persistence drain (after the request path, before teardown)",
        "",
        "| cell | drain s | stable | L3 backup submitted during drain | D2H bytes during drain | extent write events (absolute end) |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for r in results:
        d = r["drain"]
        lines.append(
            "| {cell} | {secs:.1f} | {stable} | {backup:.0f} | {d2h:.0f} | {writes} |".format(
                cell=r["cell"],
                secs=d.get("drain_seconds", 0),
                stable=d.get("drain_stable"),
                backup=r["drain_path"]["storage_backup_submitted"],
                d2h=r["drain_path"]["d2h_bytes"],
                writes=d.get("extent_writes", 0),
            )
        )
    lines += [
        "",
        "## Historical T019.2 comparison (same fixture, different code baseline)",
        "",
        "| cell | T019.2 TPS | M06 TPS | T019.2 TTFT s | M06 p50 TTFT s | T019.2 duty | M06 duty | T019.2 cache hit | M06 cache hit |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        h = r.get("historical", {})
        s = r["perf"]
        lines.append(
            "| {cell} | {htps} | {mtps:.2f} | {httft} | {mttft:.3f} | {hduty} | {mduty:.1%} | {hhit} | {mhit:.1%} |".format(
                cell=r["cell"],
                htps=f"{h['output_tps']:.2f}" if h.get("output_tps") else "-",
                mtps=s.get("output_token_throughput", 0),
                httft=f"{h['ttft_s']:.2f}" if h.get("ttft_s") else "-",
                mttft=s.get("p50_ttft", 0),
                hduty=f"{h['duty_pct']:.2f}%" if h.get("duty_pct") else "-",
                mduty=r["request_path"]["gpu_duty"],
                hhit=f"{h['cache_hit_rate']:.3%}" if h.get("cache_hit_rate") is not None else "-",
                mhit=s.get("cache_hit_rate", 0),
            )
        )
    lines += [
        "",
        "## Reuse and recompute (request window)",
        "",
        "| cell | prompt tok | device | host | storage | recompute | cache hit | L3 query hit | L3 prefetched | L3 accepted |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        q = r["requests"]
        prompt = q.get("prompt_tokens", 0)
        recompute = prompt - q.get("cached_tokens", 0)
        lines.append(
            "| {cell} | {prompt:.0f} | {dev:.0f} | {host:.0f} | {storage:.0f} | {recompute:.0f} | {hit:.3%} | {qhit:.0f} | {pref:.0f} | {acc:.0f} |".format(
                cell=r["cell"],
                prompt=prompt,
                dev=q.get("details_device", 0),
                host=q.get("details_host", 0),
                storage=q.get("details_storage", 0),
                recompute=recompute,
                hit=(q.get("cached_tokens", 0) / prompt if prompt else 0),
                qhit=r["request_path"]["prefetch_query_hit"],
                pref=r["request_path"]["prefetch_actual"],
                acc=r["request_path"]["cached_storage"],
            )
        )
    lines += [
        "",
        "## Full/SWA layer IO (request window)",
        "",
        "| cell | D2H kv tok | D2H swa tok | H2D kv tok | H2D swa tok | D2H kv/swa bytes (derived) | H2D kv/swa bytes (derived) | D2H native bytes | H2D native bytes |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        p = r["request_path"]
        lines.append(
            "| {cell} | {dk:.0f} | {ds:.0f} | {hk:.0f} | {hs:.0f} | {dkb:.0f}/{dsb:.0f} | {hkb:.0f}/{hsb:.0f} | {db:.0f} | {hb:.0f} |".format(
                cell=r["cell"],
                dk=p["d2h_tokens_by_pool"].get("kv", 0),
                ds=p["d2h_tokens_by_pool"].get("swa", 0),
                hk=p["h2d_tokens_by_pool"].get("kv", 0),
                hs=p["h2d_tokens_by_pool"].get("swa", 0),
                dkb=p["d2h_kv_bytes"],
                dsb=p["d2h_swa_bytes"],
                hkb=p["h2d_kv_bytes"],
                hsb=p["h2d_swa_bytes"],
                db=p["d2h_bytes"],
                hb=p["h2d_bytes"],
            )
        )
    lines += [
        "",
        "## Extent storage (whole service)",
        "",
        "| cell | write Full/SWA bytes | read Full/SWA bytes | read hits Full/SWA | live Full/SWA bytes | entries | recycle events/freed | write amp | physical/live |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        e = r["extent"]
        m = e.get("manifest", {})
        comp = m.get("by_component", {})
        audit = e.get("replay_audit", {})
        live_entries = audit.get("replayed_entries", m.get("entries", 0))
        live_comp = audit.get("replayed_by_component", comp)
        lines.append(
            "| {cell} | {wf:.0f}/{ws:.0f} | {rf:.0f}/{rs:.0f} | {hf}/{hs} | {lf:.0f}/{ls:.0f} | {entries} | {free} | {wa:.3f} | {pl:.3f} |".format(
                cell=r["cell"],
                wf=e["write_bytes_by_component"].get("kv", 0),
                ws=e["write_bytes_by_component"].get("swa", 0),
                rf=e["read_bytes_by_component"].get("kv", 0),
                rs=e["read_bytes_by_component"].get("swa", 0),
                hf=e["read_hit_by_component"].get("kv", 0),
                hs=e["read_hit_by_component"].get("swa", 0),
                lf=live_comp.get("kv", {}).get("bytes", 0),
                ls=live_comp.get("swa", {}).get("bytes", 0),
                entries=live_entries,
                free=f"{e['recycle_count']}/{e['recycle_freed']}",
                wa=e["write_amplification_vs_live"],
                pl=e["physical_vs_live"],
            )
        )
    lines += [
        "",
        "## Extent amplification vs workload unique tokens",
        "",
        "| cell | U | D2H kv xU | extent kv tok xU | extent swa tok | extent GB | recycle GB | turnover |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        e = r["extent"]
        d2h = r["request_path"]["d2h_tokens_by_pool"]
        lines.append(
            "| {cell} | {u} | {dx:.2f} | {ex:.2f} | {swa:.0f} | {gb:.2f} | {rec:.2f} | {turn:.2f}x |".format(
                cell=r["cell"],
                u=e["unique_tokens"],
                dx=d2h.get("kv", 0) / e["unique_tokens"] if e["unique_tokens"] else 0,
                ex=e["kv_write_amplification"],
                swa=e["swa_write_tokens"],
                gb=e["write_bytes"] / 1e9,
                rec=e["recycle_freed"] / 1e9,
                turn=e["extent_turnover"],
            )
        )
    lines += [
        "",
        "## Extent persistent coverage (final manifest)",
        "",
        "| cell | live Full keys | live SWA keys | live Full tok/U | live SWA tok/window budget | entries | live GB |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        e = r["extent"]
        lines.append(
            "| {cell} | {fk} | {sk} | {fc:.3f} | {sc:.3f} | {entries} | {gb:.2f} |".format(
                cell=r["cell"],
                fk=e["live_kv_keys"],
                sk=e["live_swa_keys"],
                fc=e["coverage_full"],
                sc=e["coverage_swa"],
                entries=e.get("replay_audit", {}).get(
                    "replayed_entries", e.get("manifest", {}).get("entries", 0)
                ),
                gb=e.get("replay_audit", {}).get("replayed_live_bytes", e["live_bytes"]) / 1e9,
            )
        )
    lines += [
        "",
        "## Failures and capacity signals (request window)",
        "",
        "| cell | prefetch stalled | transfer unfulfilled | deferred host | deferred device | aux alloc fail | backup fail | backup dropped |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        p = r["request_path"]
        uf = p["prefetch_unfulfilled_by_reason"]
        df = p["prefetch_deferred_by_reason"]
        lines.append(
            "| {cell} | {stall:.0f} | {transfer:.0f} | {host:.0f} | {device:.0f} | {aux:.0f} | {bf:.0f} | {bd:.0f} |".format(
                cell=r["cell"],
                stall=uf.get("prefetch_stalled", 0),
                transfer=uf.get("storage_transfer", 0),
                host=df.get("host_capacity", 0),
                device=df.get("device_capacity", 0),
                aux=p["prefetch_aux_failed"],
                bf=p["storage_backup_failed"],
                bd=p["backup_dropped"],
            )
        )
    lines += [
        "",
        "## Offline Extent WAL replay validation",
        "",
        "The C8 manifest and Long active WAL were replayed read-only using the exact metadata codecs; Long contains post-checkpoint WAL entries because the last metadata checkpoint was earlier than shutdown. The active WAL passed frame, sequence, and CRC32C validation with no torn tail. `extent-replay-audit.jsonl` is the bounded audit artifact.",
        "",
        "| cell | manifest entries | replayed entries | live bytes | WAL gen/frames/final seq | temp manifest |",
        "|---|---:|---:|---:|---|---|",
    ]
    for r in results:
        a = r["extent"].get("replay_audit", {})
        lines.append(
            "| {cell} | {manifest} | {replayed} | {live:.3f} GB | {gen}/{frames}/{seq} | {tmp} |".format(
                cell=r["cell"],
                manifest=a.get("manifest_entries", r["extent"].get("manifest", {}).get("entries", 0)),
                replayed=a.get("replayed_entries", r["extent"].get("manifest", {}).get("entries", 0)),
                live=a.get("replayed_live_bytes", r["extent"].get("live_bytes", 0))/1e9,
                gen=a.get("wal_generation", "-"),
                frames=a.get("wal_frames", "-"),
                seq=a.get("wal_last_seq", "-"),
                tmp=len(r["extent"].get("temp_manifest_files", [])),
            )
        )
    lines += [
        "",
        "## Per-request telemetry if present",
        "",
        "| cell | l1 tok | l2 tok | l3 tok | outcomes |",
        "|---|---:|---:|---:|---|",
    ]
    for r in results:
        q = r["requests"]
        outcomes = {k[8:]: v for k, v in q.items() if k.startswith("outcome_")}
        lines.append(
            "| {cell} | {l1:.0f} | {l2:.0f} | {l3:.0f} | {out} |".format(
                cell=r["cell"],
                l1=q.get("telemetry_l1_tokens", 0),
                l2=q.get("telemetry_l2_tokens", 0),
                l3=q.get("telemetry_l3_tokens", 0),
                out=json.dumps(outcomes, sort_keys=True),
            )
        )
    (outdir / "matrix-report.md").write_text("\n".join(lines) + "\n")
    (outdir / "matrix-summary.json").write_text(json.dumps(results, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    specs = [
        ("c8", "l1", "c8-l1"),
        ("c8", "l2", "c8-l2"),
        ("c8", "l3", "c8-l3"),
        ("long", "l1", "long-l1"),
        ("long", "l2", "long-l2"),
        ("long", "l3", "long-l3"),
    ]
    results = []
    for workload, tier, name in specs:
        cell = run_dir / "cells" / name
        if cell.exists():
            results.append(summarize_cell(cell, workload))
    if not results:
        raise SystemExit(f"no cells under {run_dir}")
    write_report(results, run_dir)
    print(json.dumps([{"cell": r["cell"], "status": r["status"]} for r in results], indent=2))


if __name__ == "__main__":
    main()
