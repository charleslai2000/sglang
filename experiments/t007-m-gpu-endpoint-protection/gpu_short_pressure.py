#!/usr/bin/env python3
"""Run the first three frozen M06 rounds in concurrent real-GPU waves."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import pickle
import time
import urllib.request
import uuid
from pathlib import Path


BASE = Path("/data/tmp/T007/T007-J-20261217/fixtures")
URL = "http://127.0.0.1:31802"


def token_hash(tokens: list[int]) -> str:
    return hashlib.sha256(",".join(map(str, tokens)).encode()).hexdigest()


def post(route: str, payload: dict | None = None) -> dict:
    request = urllib.request.Request(
        URL + route,
        data=json.dumps(payload or {}).encode(),
        headers={"Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=900) as response:
        body = response.read()
    if not body:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"text": body.decode(errors="replace")}


def generate(row: dict, prompt: list[int], oracle_tokens: int) -> tuple[dict, list[int]]:
    rid = str(uuid.uuid4())
    started = time.monotonic()
    response = post(
        "/generate",
        {
            "rid": rid,
            "input_ids": prompt,
            "sampling_params": {
                "temperature": 0.0,
                "top_k": 1,
                "max_new_tokens": 256,
                "ignore_eos": True,
            },
            "return_logprob": True,
            "stream": False,
        },
    )
    meta = response.get("meta_info", {})
    output_rows = meta.get("output_token_logprobs") or []
    output_ids = [int(item[1]) for item in output_rows]
    if len(output_ids) != 256:
        raise RuntimeError(f"rid {rid}: expected 256 output IDs, got {len(output_ids)}")
    record = {
        "rid": rid,
        "response_id": meta.get("id"),
        "send_position": int(row["send_position"]),
        "client": int(row["client"]),
        "round": int(row["round"]),
        "history_mode": "fixed_simulated" if row["condition"] == "E" else "actual_model_output",
        "fixture_prompt_sha256": row["prompt_sha"],
        "submitted_prompt_sha256": token_hash(prompt),
        "submitted_matches_fixture": prompt == row["prompt"],
        "prompt_tokens": len(prompt),
        "oracle_tokens": oracle_tokens,
        "cached_tokens": int(meta.get("cached_tokens") or 0),
        "output_sha256": token_hash(output_ids),
        "output_tokens": len(output_ids),
        "latency_seconds": time.monotonic() - started,
    }
    return record, output_ids


def run_condition(condition: str, out: dict, output_path: Path, count: int) -> None:
    fixture_path = BASE / f"{condition}-short.pkl"
    payload = pickle.loads(fixture_path.read_bytes())
    fixture = payload["fixture"]
    order = payload["m06_order"]
    if (
        payload.get("condition") != condition
        or payload.get("fixture_requests_verified") != 800
        or len(fixture) != 800
        or len(order) != 800
        or not 0 < count <= 800
    ):
        raise RuntimeError(f"invalid frozen fixture manifest for {condition}")
    for pos, (row, identity) in enumerate(zip(fixture[:count], order[:count])):
        if (
            row["send_position"] != pos
            or row["client"] != identity["client"]
            or len(row["prompt"]) != identity["len"]
            or row["prompt_sha"] != identity["sha"]
            or token_hash(row["prompt"])[:16] != row["prompt_sha"]
        ):
            raise RuntimeError(f"frozen request identity/hash mismatch at {condition}:{pos}")

    post("/flush_cache")
    rows = fixture[:count]
    previous: dict[int, tuple[list[int], list[int], dict]] = {}
    records = []
    round_summaries = []
    # The frozen first 120 positions are three 40-client waves. Each wave
    # enters the real Scheduler concurrently; admission and active-batch size
    # remain owned by upstream Scheduler/PrefillAdder.
    for start in range(0, count, 40):
        wave = rows[start : min(start + 40, count)]
        if len({int(row["client"]) for row in wave}) != len(wave):
            raise RuntimeError(f"duplicate client in frozen wave {condition}:{start}")
        prepared = []
        for row in wave:
            row = dict(row)
            row["condition"] = condition
            client = int(row["client"])
            prompt = list(row["prompt"])
            if condition == "F" and int(row["round"]) > 0:
                previous_prompt, previous_output, previous_row = previous[client]
                new_input_start = len(previous_row["prompt"]) + len(previous_row["output"])
                prompt = previous_prompt + previous_output + list(row["prompt"][new_input_start:])
                same_client_oracle = len(previous_prompt) + len(previous_output) - 1
                oracle_tokens = max(
                    same_client_oracle, int(row.get("oracle_cross_client_tokens", 0))
                )
            else:
                oracle_tokens = int(row["oracle_tokens"])
            prepared.append((row, prompt, oracle_tokens))

        started = time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(prepared)) as pool:
            futures = [
                pool.submit(generate, row, prompt, oracle_tokens)
                for row, prompt, oracle_tokens in prepared
            ]
            completed = [future.result() for future in futures]
        wave_records = []
        for ((row, prompt, _), (record, output_ids)) in zip(prepared, completed):
            client = int(row["client"])
            previous[client] = (prompt, output_ids, row)
            wave_records.append(record)
        records.extend(wave_records)
        round_summaries.append(
            {
                "round": int(wave[0]["round"]),
                "requests": len(wave),
                "oracle_tokens": sum(item["oracle_tokens"] for item in wave_records),
                "cached_tokens": sum(item["cached_tokens"] for item in wave_records),
                "fully_matched_requests": sum(
                    item["cached_tokens"] == item["oracle_tokens"]
                    for item in wave_records
                ),
                "wall_seconds": time.monotonic() - started,
                "records": wave_records,
            }
        )
        out[condition] = {
            "fixture_identity_verified": True,
            "requests": len(records),
            "rounds": round_summaries,
        }
        output_path.write_text(json.dumps(out, indent=2) + "\n")

    out[condition]["flush_result"] = post("/flush_cache")
    output_path.write_text(json.dumps(out, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--requests", type=int, default=120)
    parser.add_argument("--condition", choices=("E", "F", "both"), default="both")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = {}
    conditions = ("E", "F") if args.condition == "both" else (args.condition,)
    for condition in conditions:
        run_condition(condition, result, args.output, args.requests)
    print(json.dumps({key: {"requests": value["requests"], "rounds": [
        {k: v for k, v in row.items() if k != "records"} for row in value["rounds"]
    ]} for key, value in result.items()}, indent=2))


if __name__ == "__main__":
    main()
