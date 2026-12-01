#!/usr/bin/env python3
"""T020.1 — turn the exact-length prompts into the fixture the E4B steady driver wants.

`control/gemma4-rtx3090-throughput-scheduling/runs/t007_steady_c32.py` expects rows
of pre-tokenised ``input_ids``. Reusing that script (and its `rotate` / `cached`
variants) keeps the load definition identical to the E4B line instead of inventing
a new one.

  python make_steady_fixture.py --out fixture-1024.json --rows 32 --len 1024
"""

from __future__ import annotations

import argparse
import json
import pathlib

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t020")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--rows", type=int, default=32)
    ap.add_argument("--len", type=int, default=1024)
    ap.add_argument("--tokenizer", default="/data/sglang-hicache/gemma4-12b/model")
    args = ap.parse_args()

    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(args.tokenizer, trust_remote_code=True)
    lines = (DATA / f"fixtures/prompt-{args.len}.jsonl").read_text().splitlines()
    texts = [
        json.loads(line)["conversations"][0]["content"]
        for line in lines
        if line.strip()
    ]
    ids = tok(texts[0]).input_ids
    if len(ids) != args.len:
        raise SystemExit(f"fixture text tokenises to {len(ids)}, expected {args.len}")

    # Distinct rows so the radix tree holds 32 separate prefixes. The per-row
    # difference sits early in the prompt, because the driver's `rotate` variant
    # rewrites the token at len-new_tokens and would otherwise collapse the rows
    # back into one shared prefix.
    rows = []
    for i in range(args.rows):
        row = list(ids)
        row[100] = 200 + i
        rows.append({"input_ids": row, "output_len": 256})

    pathlib.Path(args.out).write_text(json.dumps(rows))
    print(f"wrote {args.out}: {len(rows)} rows x {len(ids)} tokens")


if __name__ == "__main__":
    main()
