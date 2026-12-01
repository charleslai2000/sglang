#!/usr/bin/env python3
"""T020 — re-derive the reported service/decode metrics from the raw client records.

Nothing here trusts the summary tables: every number is parsed out of the official
client's own output (`client.log` for `sglang.benchmark.serving`,
`one-batch.jsonl` for `sglang.benchmark.one_batch_server`) and then cross-checked
against an independently computable identity. A mismatch is reported, not hidden.

  python verify_client_records.py [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t020")

# (tag, kind, clients, out_len) — every cell that contributes to the baseline.
CELLS = [
    ("t020-dec1k", "batch", 32, 128),
    ("t020-dec8k", "batch", 32, 128),
    ("t020-dec16k", "batch", 32, 128),
    ("t020-dec30k", "batch", 32, 128),
    ("t020-dec1k-shared", "batch", 32, 128),
    ("t020-dec30k-shared", "batch", 32, 128),
    ("t020-serv64", "serving", 32, 256),
    ("t020-serv1k", "serving", 32, 256),
    ("t020-serv64-cold", "serving", 32, 256),
    ("t020-serv1k-cold", "serving", 32, 256),
]

KV = re.compile(r"^([A-Za-z][A-Za-z0-9 ()\-/]*?):\s+(.+?)\s*$")


def num(text: str) -> float | None:
    m = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return float(m.group()) if m else None


def parse_serving(path: pathlib.Path) -> dict:
    out: dict = {}
    if not path.exists():
        return out
    for line in path.read_text(errors="replace").splitlines():
        m = KV.match(line.strip())
        if not m:
            continue
        key, val = m.group(1).strip(), m.group(2).strip()
        v = num(val)
        if v is not None:
            out.setdefault(key, v)
    return out


def parse_batch(path: pathlib.Path) -> dict:
    if not path.exists():
        return {}
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    return rows[-1] if rows else {}


def rel(a: float, b: float) -> float:
    return abs(a - b) / max(abs(b), 1e-9) * 100.0


def verify_serving(tag: str, clients: int, out_len: int) -> dict:
    rec = DATA / tag / "client.log"
    r = parse_serving(rec)
    row = {
        "cell": tag,
        "kind": "serving",
        "source": str(rec),
        "requests": r.get("Successful requests"),
        "prompt_tokens": r.get("Total prompt tokens"),
        "cached_tokens": r.get("Total cached tokens"),
        "cached_device": r.get("Device"),
        "cached_host": r.get("Host"),
        "generated_tokens": r.get("Total generated tokens"),
        "generated_retokenized": r.get("Total generated tokens (retokenized)"),
        "duration_s": r.get("Benchmark duration (s)"),
        "output_tps": r.get("Output token throughput (tok/s)"),
        "total_tps": r.get("Total token throughput (tok/s)"),
        "ttft_mean_ms": r.get("Mean TTFT (ms)"),
        "ttft_p50_ms": r.get("Median TTFT (ms)"),
        "ttft_p95_ms": r.get("P95 TTFT (ms)"),
        "tpot_mean_ms": r.get("Mean TPOT (ms)"),
        "tpot_p50_ms": r.get("Median TPOT (ms)"),
        "tpot_p95_ms": r.get("P95 TPOT (ms)"),
        "itl_p99_ms": r.get("P99 ITL (ms)"),
        "concurrency": r.get("Concurrency"),
        "hit_rate_pct": r.get("Cache hit rate"),
    }
    checks = []
    if row["generated_tokens"] and row["duration_s"]:
        row["output_tps_derived"] = row["generated_tokens"] / row["duration_s"]
        checks.append(
            (
                "output_tps == generated/duration",
                rel(row["output_tps_derived"], row["output_tps"]) < 1.0,
                f"{row['output_tps_derived']:.2f} vs {row['output_tps']:.2f}",
            )
        )
    if row["prompt_tokens"] and row["cached_tokens"] is not None:
        row["hit_rate_derived_pct"] = row["cached_tokens"] / row["prompt_tokens"] * 100
        checks.append(
            (
                "hit_rate == cached/prompt",
                abs(row["hit_rate_derived_pct"] - row["hit_rate_pct"]) < 0.05,
                f"{row['hit_rate_derived_pct']:.2f}% vs {row['hit_rate_pct']:.2f}%",
            )
        )
        checks.append(
            (
                "cached == device + host",
                abs(row["cached_device"] + row["cached_host"] - row["cached_tokens"])
                < 1,
                f"{row['cached_device']:.0f}+{row['cached_host']:.0f} vs {row['cached_tokens']:.0f}",
            )
        )
        checks.append(
            (
                "host tier unused (L1-only)",
                row["cached_host"] == 0,
                f"host={row['cached_host']:.0f}",
            )
        )
    if row["concurrency"] and row["tpot_mean_ms"]:
        row["output_tps_from_tpot"] = row["concurrency"] * 1000.0 / row["tpot_mean_ms"]
        # Only a sanity band: TPOT excludes the first token and the queueing tail.
        checks.append(
            (
                "output_tps within 10% of conc/TPOT",
                rel(row["output_tps_from_tpot"], row["output_tps"]) < 10.0,
                f"{row['output_tps_from_tpot']:.0f} vs {row['output_tps']:.0f}",
            )
        )
    if row["generated_tokens"] and row["generated_retokenized"]:
        delta = row["generated_tokens"] - row["generated_retokenized"]
        row["retokenize_delta_pct"] = delta / row["generated_tokens"] * 100.0
        # Detokenise->retokenise is not an identity for arbitrary generated text
        # (byte-fallback and special tokens); it is an identity for the all-hot
        # cells, whose 320 responses are byte-identical. Allow 1.5 % and report it.
        checks.append(
            (
                "generated == retokenized within 1.5 %",
                abs(row["retokenize_delta_pct"]) < 1.5,
                f"{row['generated_tokens']:.0f} vs {row['generated_retokenized']:.0f} "
                f"({row['retokenize_delta_pct']:+.2f} %)",
            )
        )
    if row["requests"] and row["generated_tokens"]:
        row["out_tokens_per_request"] = row["generated_tokens"] / row["requests"]
        checks.append(
            (
                "generated == requests x out_len",
                abs(row["out_tokens_per_request"] - out_len) < 0.5,
                f"{row['out_tokens_per_request']:.2f} vs {out_len}",
            )
        )
    row["checks"] = checks
    row["ok"] = all(c[1] for c in checks)
    return row


def verify_batch(tag: str, clients: int, out_len: int) -> dict:
    rec = DATA / tag / "one-batch.jsonl"
    r = parse_batch(rec)
    row = {
        "cell": tag,
        "kind": "batch",
        "source": str(rec),
        "requests": r.get("batch_size"),
        "input_len": r.get("input_len"),
        "prompt_tokens": (r.get("batch_size") or 0) * (r.get("input_len") or 0),
        "hit_rate_pct": (r.get("cache_hit_rate") or 0) * 100.0,
        "duration_s": r.get("latency"),
        "ttft_mean_ms": None,
        "ttft_p50_ms": (r.get("last_ttft") or 0) * 1000.0,
        "output_tps": r.get("output_throughput"),
        "total_tps": r.get("overall_throughput"),
        "prefill_tps": r.get("input_throughput"),
        "last_gen_tps": r.get("last_gen_throughput"),
    }
    row["cached_tokens"] = round(
        row["prompt_tokens"] * (r.get("cache_hit_rate") or 0.0)
    )
    # 32 x 1 frees the one request that paid for the cold prefix; the rest hit.
    if row["input_len"]:
        complete = row["cached_tokens"] / row["input_len"]
        row["shared_prefix_hits"] = complete
    checks = []
    if row["duration_s"] and row["ttft_p50_ms"] is not None:
        step = (row["duration_s"] - row["ttft_p50_ms"] / 1000.0) / (out_len - 1)
        row["decode_ms_per_step"] = step * 1000.0
        row["output_tps_derived"] = clients / step
        checks.append(
            (
                "output_tps == batch/decode_step",
                rel(row["output_tps_derived"], row["output_tps"]) < 1.0,
                f"{row['output_tps_derived']:.1f} vs {row['output_tps']:.1f}",
            )
        )
        # Observation, not an identity: the server's own steady-state decode rate
        # and the client's end-to-end rate differ by whatever one-off tail the
        # client waits for after the last token.
        row["stepping_vs_server_pct"] = (
            row["last_gen_tps"] / row["output_tps"] - 1.0
        ) * 100.0
    if row["prefill_tps"] and row["ttft_p50_ms"]:
        row["prefill_tps_derived"] = row["prompt_tokens"] / (
            row["ttft_p50_ms"] / 1000.0
        )
        checks.append(
            (
                "prefill_tps == prompt_tokens/ttft",
                rel(row["prefill_tps_derived"], row["prefill_tps"]) < 1.0,
                f"{row['prefill_tps_derived']:.0f} vs {row['prefill_tps']:.0f}",
            )
        )
    if row.get("shared_prefix_hits") is not None:
        # Observation: with a shared prompt the cached tokens should be a whole
        # number of fixture prefixes; a fractional value means the pool could not
        # retain them all (see the 30K shared cell).
        row["cached_prefixes_equivalent"] = row["shared_prefix_hits"]
    row["checks"] = checks
    row["ok"] = all(c[1] for c in checks)
    trace = DATA / tag / "nsys-analysis.json"
    if trace.exists():
        t = json.loads(trace.read_text())
        per_step = t["total_ms"] / t["steps"]
        row["nsys_per_step_ms"] = per_step
        row["nsys_output_tps"] = clients * 1000.0 / per_step
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(DATA / "verify-client-records.json"))
    args = ap.parse_args()

    rows = []
    for tag, kind, clients, out_len in CELLS:
        if not (DATA / tag).exists():
            continue
        row = (
            verify_serving(tag, clients, out_len)
            if kind == "serving"
            else verify_batch(tag, clients, out_len)
        )
        rows.append(row)

    pathlib.Path(args.json).write_text(json.dumps(rows, indent=2))

    def fmt(v, nd=2):
        if v is None:
            return "—"
        return f"{v:,.{nd}f}" if isinstance(v, float) else f"{v:,}"

    print(
        "| cell | req | prompt tok | cached tok | hit % | out tok/s (client) | derived | nsys-implied | server steady | TTFT ms | TPOT ms | ok |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(
            f"| {r['cell']} | {fmt(r.get('requests'), 0)} | {fmt(r.get('prompt_tokens'), 0)} "
            f"| {fmt(r.get('cached_tokens'), 0)} | {fmt(r.get('hit_rate_pct'))} "
            f"| {fmt(r.get('output_tps'))} | {fmt(r.get('output_tps_derived'))} "
            f"| {fmt(r.get('nsys_output_tps'))} | {fmt(r.get('last_gen_tps'))} "
            f"| {fmt(r.get('ttft_mean_ms') if r.get('ttft_mean_ms') is not None else r.get('ttft_p50_ms'))} "
            f"| {fmt(r.get('tpot_mean_ms') or r.get('decode_ms_per_step'))} "
            f"| {'PASS' if r['ok'] else 'CHECK'} |"
        )
    print()
    for r in rows:
        for name, ok, detail in r["checks"]:
            if not ok:
                print(f"FAIL {r['cell']}: {name} ({detail})")
    print(
        f"\n{sum(1 for r in rows if r['ok'])}/{len(rows)} cells pass every identity check"
    )
    print(f"json: {args.json}")


if __name__ == "__main__":
    main()
