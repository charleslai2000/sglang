#!/usr/bin/env python3
"""T020 — collapse the cell artefacts into one table.

Reads, per cell: ``manifest.txt`` (pools, share mode), ``one-batch.jsonl`` (batch
cells) or ``client.log`` (serving cells), and ``nsys-analysis.json`` when the
decode window was captured. Nothing is recomputed from raw logs beyond the
single derived decode step time, which is stated in the table header.
"""

from __future__ import annotations

import json
import pathlib
import re

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t020")
CELLS = [
    ("t020-dec1k", "decode b32 / 1K"),
    ("t020-dec8k", "decode b32 / 8K"),
    ("t020-dec16k", "decode b32 / 16K"),
    ("t020-dec30k", "decode b32 / 30K"),
    ("t020-dec1k-shared", "decode b32 / 1K, shared prompt"),
    ("t020-dec30k-shared", "decode b32 / 30K, shared prompt"),
    ("t020-serv64", "serving c32 / 64\u2192256"),
    ("t020-serv1k", "serving c32 / 1024\u2192256"),
]
KV = re.compile(r"^([A-Za-z][^:]*):\s*(.+)$")


def read_manifest(cell: pathlib.Path) -> dict:
    out = {}
    path = cell / "manifest.txt"
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        for token in line.split():
            if "=" in token:
                k, v = token.split("=", 1)
                out[k] = v
    return out


def read_batch_jsonl(cell: pathlib.Path) -> dict | None:
    path = cell / "one-batch.jsonl"
    if not path.exists():
        return None
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    return rows[-1] if rows else None


def read_serving_log(cell: pathlib.Path) -> dict:
    path = cell / "client.log"
    out = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        m = KV.match(line.strip())
        if not m:
            continue
        key, val = m.group(1).strip(), m.group(2).strip()
        if key in (
            "Successful requests",
            "Backend",
            "Benchmark duration (s)",
            "Request throughput (req/s)",
            "Output token throughput (tok/s)",
            "Total Token throughput (tok/s)",
            "Mean TTFT (ms)",
            "Median TTFT (ms)",
            "Mean TPOT (ms)",
            "Median TPOT (ms)",
            "Mean ITL (ms)",
            "Median ITL (ms)",
            "Mean E2E Latency (ms)",
            "Median E2E Latency (ms)",
            "Total input tokens",
            "Total generated tokens",
        ):
            out[key] = val
    return out


def read_prompts(cell: pathlib.Path) -> str:
    path = cell / "client.log"
    if not path.exists():
        return ""
    for line in path.read_text().splitlines():
        if line.startswith("cache hit rate:"):
            return line.split(":", 1)[1].strip()
    return ""


def main() -> None:
    rows = []
    for name, label in CELLS:
        cell = DATA / name
        if not cell.exists():
            continue
        man = read_manifest(cell)
        row = {
            "cell": name,
            "label": label,
            "pools": man.get("pinned_full", "?") + "/" + man.get("pinned_swa", "?"),
            "chunk": man.get("chunk", "?"),
            "share": man.get("share", "0"),
            "kind": man.get("kind", "?"),
        }
        batch = read_batch_jsonl(cell)
        if batch:
            lat = float(batch.get("latency") or 0)
            ttft = float(batch.get("last_ttft") or 0)
            out_len = int(batch.get("output_len") or 0)
            row.update(
                {
                    "input_len": batch.get("input_len"),
                    "output_len": out_len,
                    "batch": batch.get("batch_size"),
                    "latency_s": round(lat, 3),
                    "ttft_s": round(ttft, 3),
                    "decode_step_ms": round(
                        1000.0 * (lat - ttft) / max(1, out_len - 1), 3
                    )
                    if out_len > 1
                    else None,
                    "out_tps": round(float(batch.get("output_throughput") or 0), 2),
                    "cache_hit": read_prompts(cell),
                }
            )
        else:
            srv = read_serving_log(cell)
            row.update(
                {
                    "input_len": man.get("input_len"),
                    "batch": man.get("clients"),
                    "req_s": srv.get("Request throughput (req/s)"),
                    "out_tps": srv.get("Output token throughput (tok/s)"),
                    "ttft_ms_mean": srv.get("Mean TTFT (ms)"),
                    "itl_ms_mean": srv.get("Mean ITL (ms)"),
                    "tpot_ms_mean": srv.get("Mean TPOT (ms)"),
                    "duration_s": srv.get("Benchmark duration (s)"),
                    "successful": srv.get("Successful requests"),
                }
            )
        ana = cell / "nsys-analysis.json"
        if ana.exists():
            a = json.loads(ana.read_text())
            row["nsys"] = {
                "steps": a["steps"],
                "classes": {k: v["per_step_ms"] for k, v in a["classes"].items()},
            }
            gen = sum(
                v["per_step_ms"]
                for k, v in a["classes"].items()
                if k
                in (
                    "humming",
                    "lm_head",
                    "attn_swa",
                    "attn_full",
                    "attn_reduce",
                    "norm",
                    "act",
                    "rope",
                    "kvcache_store",
                    "other",
                    "gemm_other",
                )
            )
            row["nsys"]["per_step_sum_ms"] = round(gen, 3)
        rows.append(row)

    (DATA / "summary.json").write_text(json.dumps(rows, indent=2) + "\n")

    hdr = (
        "cell",
        "input",
        "batch",
        "latency s",
        "ttft s",
        "decode ms/step",
        "out tok/s",
        "pools full/swa",
    )
    print("| " + " | ".join(hdr) + " |")
    print("|" + "---|" * len(hdr))
    for r in rows:
        print(
            "| "
            + " | ".join(
                str(x)
                for x in (
                    r["label"],
                    r.get("input_len"),
                    r.get("batch"),
                    r.get("latency_s", r.get("duration_s")),
                    r.get("ttft_s", r.get("ttft_ms_mean")),
                    r.get("decode_step_ms", r.get("itl_ms_mean")),
                    r.get("out_tps"),
                    r["pools"],
                )
            )
            + " |"
        )

    print("\nper-step kernel decomposition (ms), nsys native graph time:")
    keys = (
        "humming",
        "lm_head",
        "attn_swa",
        "attn_full",
        "attn_reduce",
        "norm",
        "act",
        "rope",
        "kvcache_store",
        "other",
    )
    print("| cell | " + " | ".join(keys) + " | sum | steps |")
    print("|" + "---|" * (len(keys) + 3))
    for r in rows:
        n = r.get("nsys")
        if not n:
            continue
        print(
            "| "
            + r["label"]
            + " | "
            + " | ".join(f"{n['classes'].get(k, 0):.3f}" for k in keys)
            + f" | {n['per_step_sum_ms']:.2f} | {n['steps']} |"
        )


if __name__ == "__main__":
    main()
