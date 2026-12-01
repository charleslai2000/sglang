#!/usr/bin/env python3
"""T019.3 — single reducer for the cache-reuse / write-amplification review.

Consumes only artifacts that already exist from T019.2's six paired tier cells
(no service, no benchmark re-run) and emits the JSON that every table in
``runs/T019.3-CACHE-REUSE-AND-WRITE-AMPLIFICATION.md`` is generated from.

Sections produced per cell:
  hits      tier-served tokens and the reuse-miss split into SWA-window and
            Full-history components, measured from the contiguous prefix match
  restore   restore dispositions with their attempt-level token accounting
  writes    D<->H and extent byte/token volume, extent recycling, and the
            amplification factors against the workload's unique token positions
  sessions  per-session tail-window retention across the tiers
"""

from __future__ import annotations

import collections
import glob
import hashlib
import json
import pathlib
import re
import sys

CELLS = [
    ("c8", "l1", "c8-c40-t0192-c8x40-l1"),
    ("c8", "l2", "c8-c40-t0192-c8x40-l2"),
    ("c8", "l3", "c8-c40-t0192-c8x40-l3"),
    ("long", "l1", "long-c96-t0192-long-l1"),
    ("long", "l2", "long-c96-t0192-long-l2"),
    ("long", "l3", "long-c96-t0192-long-l3"),
]
SWA_WINDOW = 1024
FULL_BYTES_PER_TOKEN = 8192
SWA_BYTES_PER_TOKEN = 163840
EVENT_RE = re.compile(r"\bevt=([a-z_]+)")
KV_RE = re.compile(r"(\w+)=([^\s\]]+)")


def prompt_sha(ids) -> str:
    return hashlib.sha256(",".join(str(t) for t in ids).encode()).hexdigest()[:16]


def parse_prom(path: pathlib.Path) -> dict:
    out: dict[tuple[str, str | None], float] = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        if line.startswith("#") or not line.strip():
            continue
        name, _, rest = line.partition("{")
        pool = None
        if rest:
            labels, _, value = rest.rpartition("}")
            match = re.search(r'pool="([^"]+)"', labels)
            pool = match.group(1) if match else None
            value = value.strip()
        else:
            name, _, value = line.partition(" ")
            value = value.strip()
        try:
            out[(name, pool)] = out.get((name, pool), 0.0) + float(value)
        except ValueError:
            continue
    return out


def load_requests(cell_dir: pathlib.Path) -> list[dict]:
    sha_to_client = {}
    hash_log = cell_dir / "hashes.jsonl"
    if hash_log.exists():
        for line in hash_log.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                sha_to_client[rec["sha"]] = rec["client"]
    requests = []
    for path in sorted(glob.glob(str(cell_dir / "request-metrics" / "*.log"))):
        with open(path) as handle:
            for line in handle:
                if not line.strip():
                    continue
                rec = json.loads(line)
                tele = rec.get("hicache_telemetry") or {}
                params = json.loads(rec.get("request_parameters") or "{}")
                ids = params.get("input_ids") or []
                requests.append(
                    {
                        "rid": rec.get("id"),
                        "client": sha_to_client.get(prompt_sha(ids)) if ids else None,
                        "ts": rec.get("request_received_ts") or 0.0,
                        "prompt": rec.get("prompt_tokens") or 0,
                        "completion": rec.get("completion_tokens") or 0,
                        "cached": rec.get("cached_tokens") or 0,
                        "l1": tele.get("l1_tokens") or 0,
                        "l2": tele.get("l2_tokens") or 0,
                        "l3": tele.get("l3_tokens") or 0,
                        "prefilled": tele.get("newly_prefilled_tokens") or 0,
                        "outcome": tele.get("outcome"),
                        "partial_reason": tele.get("partial_reason"),
                        "invalid_reason": tele.get("invalid_reason"),
                        "authority": tele.get("matched_prefix_authority"),
                        "l3_matched": tele.get("matched_prefix_l3_tokens"),
                        "aux_required": list(tele.get("required_aux_pools") or []),
                        "aux_completed": dict(tele.get("completed_aux_units") or {}),
                        "kv_completed": tele.get("completed_kv_tokens"),
                        "restore_complete": tele.get("hybrid_restore_complete"),
                        "prefetch_origin": tele.get("prefetch_origin"),
                        "attempt": tele.get("prefetch_attempt_id"),
                    }
                )
    requests.sort(key=lambda r: r["ts"])
    return requests


def reduce_hits(requests: list[dict], prompt_step: int, has_storage: bool) -> dict:
    """Tier hits plus the reuse-miss split, per client and round.

    The benchmark runs with ``--fixed-history-tokens``, so after each response
    the client appends ``RNG`` history tokens of the same length as the
    completion instead of the ids the model generated. The reusable prefix of
    round r is therefore exactly the *previous prompt*: the previous turn's
    generated tokens are cached but never reappear in any later prompt, and the
    appended filler differs from them. Using the previous context
    (prompt + completion) as the denominator would overstate every miss by the
    completion length, which is why ``reusable = prev_prompt`` here.

    The prefix match is contiguous, so the lost suffix of length
    ``gap = prev_prompt - cached`` is exactly the tail that no tier could
    serve; its last ``min(gap, window)`` tokens are the sliding-window worth of
    state and anything before that is full-attention history.
    """
    by_client: dict[int, list[dict]] = collections.defaultdict(list)
    for rec in requests:
        if rec["client"] is not None:
            by_client[rec["client"]].append(rec)

    totals = collections.Counter()
    window_classes = collections.Counter()
    reason_tokens = collections.Counter()
    reason_requests = collections.Counter()
    sessions = []

    for client in sorted(by_client):
        recs = sorted(by_client[client], key=lambda r: r["ts"])
        prev_prompt = None
        for index, rec in enumerate(recs):
            round_no = index + 1
            totals["prompt"] += rec["prompt"]
            totals["l1"] += rec["l1"]
            totals["l2"] += rec["l2"]
            totals["l3"] += rec["l3"]
            totals["prefilled"] += rec["prefilled"]
            totals["context_end"] = max(
                totals["context_end"], rec["prompt"] + rec["completion"]
            )
            if prev_prompt is None:
                totals["new"] += rec["prompt"]
                prev_prompt = rec["prompt"]
                continue
            reusable = prev_prompt
            totals["new"] += rec["prompt"] - reusable
            hit = min(rec["cached"], reusable)
            gap = max(0, reusable - hit)
            totals["reusable"] += reusable
            totals["hit_reusable"] += hit
            totals["miss_reusable"] += gap
            window_lost = min(gap, SWA_WINDOW)
            full_lost = gap - window_lost
            totals["miss_window"] += window_lost
            totals["miss_full"] += full_lost
            window_classes[
                "resident"
                if gap == 0
                else "window_only"
                if gap <= SWA_WINDOW
                else "beyond_window"
            ] += 1

            au = rec["aux_required"]
            done = rec["aux_completed"]
            # Mutually exclusive cause, in precedence order. Each rule keys off a
            # field the service emitted; the arm decides which rules can apply.
            if has_storage and rec["restore_complete"] is False:
                reason = "restore_failed"
            elif has_storage and au and any(done.get(pool, 0) <= 0 for pool in au):
                reason = "restore_aux_failed"
            elif (
                has_storage
                and rec["partial_reason"] == "lifecycle_inapplicable"
                and (rec["l3_matched"] or 0) == 0
            ):
                reason = "l3_absent"
            elif has_storage and rec["partial_reason"] == "durable_unknown":
                reason = "l3_not_durable"
            elif gap == 0:
                reason = "resident"
            elif gap <= SWA_WINDOW:
                reason = "swa_window_evicted"
            else:
                reason = "full_history_evicted"
            reason_tokens[reason] += gap
            reason_requests[reason] += 1
            sessions.append(
                {
                    "rid": rec["rid"],
                    "client": client,
                    "round": round_no,
                    "prev_prompt": reusable,
                    "cached": hit,
                    "gap": gap,
                    "window_lost": window_lost,
                    "full_lost": full_lost,
                    "window_class": "resident"
                    if gap == 0
                    else "window_only"
                    if gap <= SWA_WINDOW
                    else "beyond_window",
                    "reason": reason,
                    "l1": rec["l1"],
                    "l2": rec["l2"],
                    "l3": rec["l3"],
                    "last_reused_tier": (
                        "none" if hit == 0 else
                        "l1" if hit <= rec["l1"] else
                        "l2" if hit <= rec["l1"] + rec["l2"] else
                        "l3"
                    ),
                    "window_reused": max(0, hit - max(0, reusable - SWA_WINDOW)),
                    "aux": au,
                    "outcome": rec["outcome"],
                    "restore_complete": rec["restore_complete"],
                }
            )
            prev_prompt = rec["prompt"]

    return {
        "totals": dict(totals),
        "window_classes": dict(window_classes),
        "reason_tokens": dict(reason_tokens),
        "reason_requests": dict(reason_requests),
        "sessions": sessions,
        "rounds": len(requests),
    }


def reduce_events(path: pathlib.Path) -> dict:
    dispositions = collections.defaultdict(lambda: collections.Counter())
    states = collections.Counter()
    causes = collections.Counter()
    extent_bytes = collections.Counter()
    extent_keys = collections.Counter()
    counters = collections.Counter()
    per_rid: dict[str, dict] = {}
    if not path.exists():
        return {}
    with path.open("r", errors="ignore") as handle:
        for line in handle:
            match = EVENT_RE.search(line)
            if not match:
                continue
            event = match.group(1)
            fields = dict(KV_RE.findall(line[line.index("evt=") :]))
            counters[event] += 1
            if event == "extent_write":
                component = fields.get("component", "-")
                try:
                    extent_bytes[("write", component)] += int(fields.get("bytes", 0))
                except ValueError:
                    pass
                try:
                    extent_keys[("write", component)] += int(fields.get("keys_n", 0))
                except ValueError:
                    pass
            elif event == "extent_read":
                component = fields.get("component", "-")
                try:
                    extent_bytes[("read", component)] += int(
                        fields.get("physical_bytes", 0)
                    )
                except ValueError:
                    pass
                try:
                    extent_keys[("read", component)] += int(fields.get("keys_n", 0))
                except ValueError:
                    pass
                try:
                    extent_keys[("read_succeeded", component)] += int(
                        fields.get("succeeded_keys", 0)
                    )
                except ValueError:
                    pass
            elif event == "extent_recycle":
                try:
                    counters["extent_recycle_freed_bytes"] += int(
                        fields.get("freed", 0)
                    )
                except ValueError:
                    pass
            elif event == "extent_eviction_radix_invalidate":
                for field in ("keys", "nodes"):
                    try:
                        counters[f"radix_invalidate_{field}"] += int(
                            fields.get(field, 0)
                        )
                    except ValueError:
                        pass
            elif event == "restore_disposition":
                key = (fields.get("disposition"), fields.get("reason"))
                dispositions[key]["n"] += 1
                for field in ("requested", "granted"):
                    try:
                        dispositions[key][field] += int(fields.get(field, 0))
                    except ValueError:
                        pass
                rid = fields.get("rid")
                if rid:
                    entry = per_rid.setdefault(rid, {})
                    try:
                        entry["granted"] = max(entry.get("granted", 0), int(fields.get("granted", 0)))
                        entry["requested"] = max(entry.get("requested", 0), int(fields.get("requested", 0)))
                    except ValueError:
                        pass
                    entry.setdefault("dispositions", []).append(
                        f"{fields.get('disposition')}:{fields.get('reason')}")
            elif event == "restore_state":
                states[(fields.get("state"), fields.get("reason"))] += 1
            elif event == "restore_recompute":
                causes[
                    (fields.get("cause"), fields.get("final_storage_survivability"))
                ] += 1
                rid = fields.get("rid")
                if rid:
                    entry = per_rid.setdefault(rid, {})
                    entry["survivability"] = fields.get("final_storage_survivability")
                    entry["recompute_cause"] = fields.get("cause")
    return {
        "counters": dict(counters),
        "extent_bytes": {f"{k[0]}|{k[1]}": v for k, v in extent_bytes.items()},
        "extent_keys": {f"{k[0]}|{k[1]}": v for k, v in extent_keys.items()},
        "dispositions": {f"{k[0]}|{k[1]}": dict(v) for k, v in dispositions.items()},
        "states": {f"{k[0]}|{k[1]}": v for k, v in states.items()},
        "recompute_causes": {f"{k[0]}|{k[1]}": v for k, v in causes.items()},
        "per_rid": per_rid,
    }


def main() -> int:
    root = pathlib.Path(__file__).resolve().parents[1]
    doc = {"window": SWA_WINDOW, "cells": {}}
    for workload, tier, name in CELLS:
        cell_dir = root / "cells" / name
        if not (cell_dir / "official-summary.json").exists():
            print(f"ERROR {name}: missing artifacts")
            return 1
        summary = json.loads((cell_dir / "official-summary.json").read_text())
        start = parse_prom(cell_dir / "metrics-at-start.prom")
        end = parse_prom(cell_dir / "metrics-at-end.prom")
        metrics = {}
        for key, value in end.items():
            if not key[0].startswith("sglang:"):
                continue
            metrics[f"{key[0]}|{key[1] or '-'}"] = value - start.get(key, 0.0)
        requests = load_requests(cell_dir)
        prompt_step = 1024 if workload == "c8" else 5000
        hits = reduce_hits(requests, prompt_step, has_storage=(tier == "l3"))
        events = reduce_events(cell_dir / "server.log")

        # Write-volume bookkeeping. `unique_tokens` is the number of distinct
        # cached positions the workload creates: the union of every client's
        # final context.
        by_client: dict[int, int] = collections.defaultdict(int)
        for rec in requests:
            if rec["client"] is not None:
                by_client[rec["client"]] = max(
                    by_client[rec["client"]], rec["prompt"] + rec["completion"]
                )
        unique_tokens = sum(by_client.values())
        writes = {
            "unique_tokens": unique_tokens,
            "clients": len(by_client),
            "final_context_tokens": max(by_client.values()) if by_client else 0,
            "d2h_backup_tokens_kv": metrics.get(
                "sglang:hicache_backup_tokens_total|kv", 0.0
            ),
            "d2h_backup_tokens_swa": metrics.get(
                "sglang:hicache_backup_tokens_total|swa", 0.0
            ),
            "d2h_backup_bytes": metrics.get("sglang:hicache_backup_bytes_total|-", 0.0),
            "h2d_load_tokens_kv": metrics.get("sglang:load_back_tokens_total|kv", 0.0),
            "h2d_load_tokens_swa": metrics.get(
                "sglang:load_back_tokens_total|swa", 0.0
            ),
            "h2d_load_bytes": metrics.get("sglang:load_back_bytes_total|-", 0.0),
            "extent_write_bytes": sum(
                v
                for k, v in events.get("extent_bytes", {}).items()
                if k.startswith("write|")
            ),
            "extent_write_keys": sum(
                v
                for k, v in events.get("extent_keys", {}).items()
                if k.startswith("write|")
            ),
            "extent_read_bytes": sum(
                v
                for k, v in events.get("extent_bytes", {}).items()
                if k.startswith("read|")
            ),
            "extent_read_keys": sum(
                v
                for k, v in events.get("extent_keys", {}).items()
                if k.startswith("read|")
            ),
            "extent_recycle_freed_bytes": events.get("counters", {}).get(
                "extent_recycle_freed_bytes", 0
            ),
            "extent_recycles": events.get("counters", {}).get("extent_recycle", 0),
            "extent_writes": events.get("counters", {}).get("extent_write", 0),
            "extent_reads": events.get("counters", {}).get("extent_read", 0),
            "radix_invalidate_keys": events.get("counters", {}).get(
                "radix_invalidate_keys", 0
            ),
            "evicted_tokens": metrics.get("sglang:evicted_tokens_total|-", 0.0),
            "prefetched_tokens": metrics.get("sglang:prefetched_tokens_total|-", 0.0),
            "backuped_tokens": metrics.get("sglang:backuped_tokens_total|-", 0.0),
            "swa_pool_tokens": metrics.get("sglang:swa_used_tokens|-", 0.0),
        }
        writes["d2h_amplification_kv"] = (
            writes["d2h_backup_tokens_kv"] / unique_tokens if unique_tokens else 0.0
        )
        writes["extent_amplification_kv"] = (
            writes["extent_write_bytes"]
            and unique_tokens
            and (
                events.get("extent_bytes", {}).get("write|kv", 0) / FULL_BYTES_PER_TOKEN
            )
            / unique_tokens
            or 0.0
        )
        writes["extent_kv_tokens"] = (
            events.get("extent_bytes", {}).get("write|kv", 0) / FULL_BYTES_PER_TOKEN
        )
        writes["extent_swa_tokens"] = (
            events.get("extent_bytes", {}).get("write|swa", 0) / SWA_BYTES_PER_TOKEN
        )
        per_rid = events.get("per_rid", {})
        for row in hits["sessions"]:
            info = per_rid.get(row["rid"]) or {}
            row["restore_granted"] = info.get("granted")
            row["survivability"] = info.get("survivability")
            row["window_in_l1"] = row["gap"] == 0
            row["window_from_restore"] = bool(info.get("granted"))
            row["window_source"] = (
                "l1" if row["gap"] == 0 else
                "l3" if info.get("survivability") == "l3" and info.get("granted") else
                "l2-host" if info.get("survivability") == "host" and info.get("granted") else
                "l2-host" if row["gap"] > 0 and (row["l2_hint"] if "l2_hint" in row else False) else
                "none")
        doc["cells"][name] = {
            "workload": workload,
            "tier": tier,
            "summary": summary,
            "requests": len(requests),
            "hits": {k: v for k, v in hits.items() if k != "sessions"},
            "sessions": hits["sessions"],
            "events": events,
            "writes": writes,
            "metrics": metrics,
        }

        t = hits["totals"]
        print(
            f"== {workload} {tier}: prompt={t['prompt']:,} reusable={t['reusable']:,} "
            f"hit={t['hit_reusable']:,} miss={t['miss_reusable']:,} "
            f"(window {t['miss_window']:,} / full {t['miss_full']:,})"
        )
        print(f"   tiers l1={t['l1']:,} l2={t['l2']:,} l3={t['l3']:,}")
        print(f"   window classes {hits['window_classes']}")
        print(
            f"   miss reasons { {k: v for k, v in sorted(hits['reason_tokens'].items(), key=lambda kv: -kv[1])} }"
        )
        print(
            f"   unique_tokens={writes['unique_tokens']:,} d2h_kv={writes['d2h_backup_tokens_kv']:,.0f} "
            f"(x{writes['d2h_amplification_kv']:.2f}) extent_kv={writes['extent_kv_tokens']:,.0f} "
            f"(x{writes['extent_amplification_kv']:.2f}) extent_swa={writes['extent_swa_tokens']:,.0f}"
        )
        print(
            f"   bytes d2h={writes['d2h_backup_bytes'] / 1e9:.2f} GB  extent_w="
            f"{writes['extent_write_bytes'] / 1e9:.2f} GB  extent_r={writes['extent_read_bytes'] / 1e9:.2f} GB  "
            f"recycled={writes['extent_recycle_freed_bytes'] / 1e9:.2f} GB"
        )
        print(f"   dispositions {events.get('dispositions', {})}")
        print(f"   recompute causes {events.get('recompute_causes', {})}")

    dest = pathlib.Path(__file__).resolve().parent / "report-data.json"
    dest.write_text(json.dumps(doc, indent=1))
    print(f"\nwrote {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
