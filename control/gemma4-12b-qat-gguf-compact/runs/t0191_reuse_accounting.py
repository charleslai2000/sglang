#!/usr/bin/env python3
"""T019.1 §1: theoretical vs actual L1 prefix reuse on the real c32 workload.

The harness re-sends each client's history plus a fresh sub-question every round
(`bench_multiturn.py`: `history.extend(sub_q_ids)`), so for a client in round r the
whole of round r-1's prompt is a reusable prefix — but the model's *generated*
tokens sit in the cache where round r+1's prompt diverges. The theoretical ceiling
is therefore computable from the token ids alone.

Reads the per-request metrics log the scheduler writes (one JSON object per request,
including `input_ids`), rebuilds the arrival order, and for every request reports:

  oracle   longest common prefix with any earlier request's tokens, capped at
           len(prompt) - 1 (the last token always has to be re-run for logits)
  actual   `cached_tokens` the scheduler reported for that request
  gap      oracle - actual

plus the telemetry split (`l1_tokens` / `l2_tokens` / `l3_tokens` /
`newly_prefilled_tokens`) and a classification of the gap.
"""

from __future__ import annotations

import glob
import json
import os
import statistics
import sys


def load_requests(cell_dir: str):
    rows = []
    for path in sorted(glob.glob(os.path.join(cell_dir, "request-metrics", "*.log"))):
        for line in open(path, errors="ignore"):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            params = row.get("request_parameters")
            if isinstance(params, str):
                try:
                    params = json.loads(params)
                except json.JSONDecodeError:
                    params = None
            ids = (params or {}).get("input_ids")
            if not ids:
                continue
            row["input_ids"] = ids
            rows.append(row)
    rows.sort(key=lambda r: r.get("request_received_ts") or r.get("forward_entry_time") or 0)
    return rows


class Trie:
    """Prefix trie over the *token* sequences of earlier prompts."""

    __slots__ = ("children", "end")

    def __init__(self) -> None:
        self.children: dict[int, "Trie"] = {}
        self.end = 0

    def insert(self, ids) -> None:
        node = self
        for token in ids:
            node = node.children.setdefault(token, Trie())
        node.end += 1

    def longest_prefix(self, ids) -> int:
        node = self
        matched = 0
        for token in ids:
            node = node.children.get(token)
            if node is None:
                break
            matched += 1
        return matched


def analyse(cell_dir: str, swa_tokens: int | None = None) -> dict:
    rows = load_requests(cell_dir)
    trie = Trie()
    total_prompt = 0
    total_oracle = 0
    total_actual = 0
    l1 = l2 = l3 = newly = 0
    per_client: dict[str, dict] = {}
    classified = {"cold": 0, "full": 0, "partial": 0, "none_but_oracle": 0}
    samples = []
    for row in rows:
        ids = row["input_ids"]
        n = len(ids)
        oracle = min(trie.longest_prefix(ids), max(n - 1, 0))
        actual = int(row.get("cached_tokens") or 0)
        tele = row.get("hicache_telemetry") or {}
        l1 += int(tele.get("l1_tokens") or 0)
        l2 += int(tele.get("l2_tokens") or 0)
        l3 += int(tele.get("l3_tokens") or 0)
        newly += int(tele.get("newly_prefilled_tokens") or 0)
        total_prompt += n
        total_oracle += oracle
        total_actual += actual
        if oracle == 0:
            classified["cold"] += 1
        elif actual >= oracle - 1:
            classified["full"] += 1
        elif actual == 0:
            classified["none_but_oracle"] += 1
        else:
            classified["partial"] += 1
        key = str(row.get("id"))
        c = per_client.setdefault(key, {"rounds": 0, "prompt": 0, "oracle": 0, "actual": 0})
        c["rounds"] += 1
        c["prompt"] += n
        c["oracle"] += oracle
        c["actual"] += actual
        if len(samples) < 12:
            samples.append(
                {
                    "id": key[:8],
                    "prompt_tokens": n,
                    "oracle": oracle,
                    "actual": actual,
                    "gap": oracle - actual,
                    "l1": tele.get("l1_tokens"),
                    "newly": tele.get("newly_prefilled_tokens"),
                }
            )
        trie.insert(ids)
    rounds_hist: dict[int, int] = {}
    for c in per_client.values():
        rounds_hist[c["rounds"]] = rounds_hist.get(c["rounds"], 0) + 1
    return {
        "cell": os.path.basename(cell_dir.rstrip("/")),
        "swa_tokens": swa_tokens,
        "requests": len(rows),
        "clients": len(per_client),
        "rounds_per_client": rounds_hist,
        "prompt_tokens": total_prompt,
        "oracle_reusable_tokens": total_oracle,
        "actual_cached_tokens": total_actual,
        "oracle_hit_rate": round(total_oracle / total_prompt, 4) if total_prompt else None,
        "actual_hit_rate": round(total_actual / total_prompt, 4) if total_prompt else None,
        "gap_tokens": total_oracle - total_actual,
        "gap_pp": round(100 * (total_oracle - total_actual) / total_prompt, 2)
        if total_prompt
        else None,
        "telemetry_l1": l1,
        "telemetry_l2": l2,
        "telemetry_l3": l3,
        "telemetry_newly_prefilled": newly,
        "classified": classified,
        "samples": samples,
        "per_request_gap_median": statistics.median(
            [s["gap"] for s in samples]
        )
        if samples
        else None,
        "prompt_len_median": statistics.median([len(r["input_ids"]) for r in rows])
        if rows
        else None,
    }


def main() -> None:
    base = "/home/ubuntu/workspaces/3rdparty/sglang-hicache/control/gemma4-12b-qat-gguf-compact/runs/cells"
    targets = sys.argv[1:] or [
        "c8-c32-h1-c32",
    ]
    out = []
    for name in targets:
        cell = os.path.join(base, name)
        if not os.path.isdir(os.path.join(cell, "request-metrics")):
            print(f"{name}: no request-metrics (skipped)", file=sys.stderr)
            continue
        result = analyse(cell)
        out.append(result)
        print(json.dumps(result))
    dest = os.environ.get(
        "T0191_OUT", "/data/sglang-hicache/gemma4-12b/runs/t0191/reuse-accounting.json"
    )
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w") as handle:
        json.dump(out, handle, indent=1)
    print("wrote", dest)


if __name__ == "__main__":
    main()
