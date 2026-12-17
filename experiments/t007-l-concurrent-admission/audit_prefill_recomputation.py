#!/usr/bin/env python3
"""Offline interval audit of the frozen T007-L E/F round-20 JSON outputs."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/data/tmp/T007/T007-L-20261217")
INPUTS = {
    "E": (
        ROOT / "E-full-attempt7/full-E.json",
        "fd533244720ebade8e3f89e068b4436f99d16e3b8b859794ba5b2523ea25a7aa",
        24_064,
        51_200,
        4_335,
        495,
    ),
    "F": (
        ROOT / "F-full/full-F.json",
        "81dad7761154eb2c73e8eea405c9a2ef0cd09d287b426c1577ac36532c09aabd",
        24_319,
        41_000,
        4_619,
        519,
    ),
}
PROMPT_LEN = 25_344


def overlap(interval: tuple[int, int], lo: int, hi: int) -> int:
    start, end = interval
    return max(0, min(end, hi) - max(start, lo))


def union_length(intervals: list[tuple[int, int]], lo: int, hi: int) -> int:
    clipped = sorted(
        (max(lo, start), min(hi, end))
        for start, end in intervals
        if max(lo, start) < min(hi, end)
    )
    total = 0
    cursor = lo
    for start, end in clipped:
        if end <= cursor:
            continue
        total += end - max(cursor, start)
        cursor = end
    return total


def main() -> None:
    for condition, (
        path, expected_sha, expected_hit, ideal, expected_extra, expected_decode
    ) in INPUTS.items():
        raw = path.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        assert actual_sha == expected_sha, (condition, actual_sha, expected_sha)
        doc = json.loads(raw)
        schedule = doc["schedule"]
        matches = {row["rid"]: row for row in schedule["first_business_matches"]}
        chunks: dict[str, list[dict]] = defaultdict(list)
        for chunk in schedule["prefill_chunks"]:
            assert chunk["tokens"] == chunk["end"] - chunk["start"]
            chunks[chunk["rid"]].append(chunk)

        retries: dict[str, dict] = {}
        for event in schedule["decode_capacity_failures"]:
            for req in event["retracted"]:
                assert req["rid"] not in retries
                retries[req["rid"]] = {
                    "send": req["send_position"],
                    "decode": req["output_tokens_forwarded"],
                }

        assert len(matches) == 40
        assert set(matches) == set(chunks)
        totals = Counter()
        details = []
        per_rid = []
        for rid, match in matches.items():
            hit = int(match["joint"])
            assert int(match["full"]) == hit == expected_hit
            attempts: list[list[dict]] = []
            current: list[dict] = []
            for chunk in chunks[rid]:
                current.append(chunk)
                if chunk["complete"]:
                    attempts.append(current)
                    current = []
            assert not current and attempts, (condition, rid, current)
            assert len(attempts) == 1 + int(rid in retries), (
                condition,
                rid,
                len(attempts),
                rid in retries,
            )
            intervals = [(int(c["start"]), int(c["end"])) for c in chunks[rid]]
            actual = sum(end - start for start, end in intervals)
            history_recompute = sum(overlap(iv, 0, hit) for iv in intervals)
            prompt_total = sum(overlap(iv, hit, PROMPT_LEN) for iv in intervals)
            prompt_union = union_length(intervals, hit, PROMPT_LEN)
            prompt_repeated = prompt_total - prompt_union
            decode = int(retries.get(rid, {}).get("decode", 0))
            decode_reprefill = sum(
                overlap(iv, PROMPT_LEN, PROMPT_LEN + decode) for iv in intervals
            )
            assert prompt_union == PROMPT_LEN - hit
            assert decode_reprefill == decode
            assert actual == prompt_union + prompt_repeated + history_recompute + decode_reprefill
            totals.update(
                actual=actual,
                history_recompute=history_recompute,
                prompt_repeated=prompt_repeated,
                decode_reprefill=decode_reprefill,
                ideal=prompt_union,
            )
            per_rid.append(
                {
                    "rid": rid,
                    "oracle_hit": hit,
                    "attempts": [
                        [[c["start"], c["end"], c["complete"]] for c in attempt]
                        for attempt in attempts
                    ],
                }
            )
            if rid in retries:
                initial_chunks = attempts[0]
                retry_chunks = [c for attempt in attempts[1:] for c in attempt]
                assert retry_chunks
                details.append(
                    {
                        "rid": rid,
                        "send": retries[rid]["send"],
                        "decode_forwarded": decode,
                        "initial_prefill": [
                            [c["start"], c["end"]] for c in initial_chunks
                        ],
                        "readmit_start": min(c["start"] for c in retry_chunks),
                        "readmit_prefill": [
                            [c["start"], c["end"]] for c in retry_chunks
                        ],
                    }
                )

        actual_extra = totals["actual"] - ideal
        assert totals["ideal"] == ideal
        assert len(details) == sum(len(e["retracted"]) for e in schedule["decode_capacity_failures"])
        assert actual_extra == totals["prompt_repeated"] + totals["decode_reprefill"]
        assert actual_extra == expected_extra
        assert totals["decode_reprefill"] == expected_decode
        print(
            json.dumps(
                {
                    "condition": condition,
                    "sha256": actual_sha,
                    "requests": len(matches),
                    "per_rid_attempt_intervals": per_rid,
                    "prefill_actual": totals["actual"],
                    "prefill_ideal": ideal,
                    "extra": actual_extra,
                    "reported_decode_only_extra": expected_decode if condition == "E" else None,
                    "increase_percent": round(100 * actual_extra / ideal, 4),
                    "history_oracle_recomputed": totals["history_recompute"],
                    "new_prompt_repeated": totals["prompt_repeated"],
                    "decode_output_reprefilled": totals["decode_reprefill"],
                    "retractions": details,
                    "deferrals_by_reason": dict(Counter(x["reason"] for x in schedule["deferrals"])),
                    "overlap_ticks_active_req_count": schedule["prefill_decode_overlap_ticks"],
                    "handoff_peak": "UNKNOWN (not persisted in frozen JSON)",
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
