#!/usr/bin/env python3
"""Build the fixed-length, all-identical prompt fixtures for T020.

Two consumers:

* ``bench_serving`` custom dataset (``--dataset-name custom``) needs JSONL
  conversations; every one of the ``--num-prompts`` rows must hold the *same*
  prompt so the prefix cache is hot for the whole measured run.
* ``bench_one_batch_server`` ``--fixed-prompt-file`` needs the bare text.

The token count is made exact by an iterative repair: decode a token sequence,
re-encode it, and append the missing tokens' text until the round trip matches.
If the tokenizer refuses to round-trip a length exactly, the achieved length is
recorded and hashed rather than silently assumed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import sys

MODEL = "/data/sglang-hicache/gemma4-12b/model"
ROOT = "/home/ubuntu/workspaces/3rdparty/sglang-hicache"
AOT = "/data/sglang-hicache/g2-quasar-runs/20261110T-g2-postrope-e5m2-quality/aot-sm86-package"
for _p in (AOT, f"{ROOT}/python", f"{ROOT}/python/sglang/kernels/aot/python"):
    if _p not in sys.path:
        sys.path.insert(0, _p)


FILLERS = (
    "The quick brown fox jumps over the lazy dog while the engineer records "
    "every kernel launch, cache lookup and scheduling decision in a notebook. ",
    "In a distant laboratory a team of researchers measured the latency of each "
    "attention layer and compared it with the previous week's profile. ",
    "Memory bandwidth, tensor throughput and issue slots are the three quantities "
    "that explain most of the numbers on this page, so we keep measuring them. ",
)


def build_text(tokenizer, target: int, seed: int) -> tuple[str, int]:
    """Longest-prefix binary search: adding one character adds at most one token.

    Random token ids do not round-trip through this tokenizer (merges change the
    count), so natural filler text is cut at the exact character boundary that
    tokenizes to ``target`` tokens. Non-monotone candidates are recorded, not
    silently accepted.
    """
    for offset in range(6):
        unit = FILLERS[(seed + offset) % len(FILLERS)]
        need = max(4096, target * 8)
        filler = (unit * (need // max(1, len(unit)) + 2))[:need]
        lo, hi = 0, len(filler)
        best = None
        while lo < hi:
            mid = (lo + hi) // 2
            n = len(tokenizer.encode(filler[:mid]))
            if n >= target:
                hi = mid
                best = mid
            else:
                lo = mid + 1
        if best is None:
            continue
        for trim in range(0, 4):
            cand = filler[: best - trim]
            if len(tokenizer.encode(cand)) == target:
                return cand, target
    text = filler[:best] if best else filler[:1]
    return text, len(tokenizer.encode(text))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--lengths", type=int, nargs="+", default=[64, 1024])
    ap.add_argument("--num-prompts", type=int, default=320)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(MODEL, trust_remote_code=True)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    manifest = {"model": MODEL, "tokenizer": type(tokenizer).__name__, "fixtures": {}}
    for target in args.lengths:
        text, got = build_text(tokenizer, target, args.seed + target)
        digest = hashlib.sha256(text.encode()).hexdigest()
        conv = {
            "conversations": [
                {"role": "user", "content": text},
                {"role": "assistant", "content": "ok"},
            ]
        }
        line = json.dumps(conv, ensure_ascii=False)
        jsonl = out / f"prompt-{target}.jsonl"
        with jsonl.open("w", encoding="utf-8") as fh:
            for _ in range(args.num_prompts):
                fh.write(line + "\n")
        fixed = out / f"prompt-{target}.txt"
        fixed.write_text(text + "\n", encoding="utf-8")
        manifest["fixtures"][str(target)] = {
            "requested_tokens": target,
            "achieved_tokens": got,
            "sha256_text": digest,
            "jsonl": str(jsonl),
            "jsonl_lines": args.num_prompts,
            "fixed_prompt_file": str(fixed),
        }
        print(f"len={target} achieved={got} sha256={digest[:16]}", flush=True)

    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest["fixtures"], indent=2))


if __name__ == "__main__":
    main()
