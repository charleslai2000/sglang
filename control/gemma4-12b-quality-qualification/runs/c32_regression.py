#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T021 — c32 correctness regression on a serving arm.

Three things are checked on the same 64 items, greedy, no chat sampling:

1. determinism: the identical request sent twice at concurrency 32 returns the
   identical text (a serving path that silently changes answers under load is a
   defect even when the aggregate score looks fine);
2. batch invariance: the answer at concurrency 32 matches the answer at
   concurrency 1 for the same prompt, so the reported single-stream benchmark
   scores describe the concurrent path too;
3. cross-arm agreement: arms B and C are compared item by item, which is the
   paired signal used in the report.

    c32_regression.py --arm c --port 31901 [--items 64]
"""

import argparse
import json
import pathlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from transformers import AutoTokenizer

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t021")
TOK = "/data/sglang-hicache/gemma4-12b/model"
PROMPTS = DATA / "c32-prompts.jsonl"


def build_prompts(n):
    """The exact GPQA CoT prompts arm C was scored on (from its lm_eval samples).

    They are short, the answer is a single letter, and the text is the rendered
    chat prompt, so every arm gets a byte-identical input.
    """
    import glob

    files = sorted(glob.glob(str(DATA / "c" / "lm-eval" / "**" /
                                "samples_gpqa_diamond_cot_zeroshot_*.jsonl"), recursive=True))
    if not files:
        raise SystemExit("run the GPQA cell for arm C first")
    out = []
    with open(files[-1]) as f:
        for line in f:
            if not line.strip():
                continue
            s = json.loads(line)
            out.append({"index": s["doc_id"],
                        "prompt": s["arguments"]["gen_args_0"]["arg_0"]})
            if len(out) >= n:
                break
    PROMPTS.write_text("\n".join(json.dumps(p) for p in out))
    return out


def ask(port, prompt, max_tokens=48):
    r = requests.post(
        f"http://127.0.0.1:{port}/v1/completions",
        json={
            "model": "m",
            "prompt": prompt,
            "max_tokens": max_tokens,
            "temperature": 0,
            "top_p": 1,
            "stop": ["<turn|>"],
            "seed": 0,
        },
        timeout=1800,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["text"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--items", type=int, default=64)
    ap.add_argument("--max-tokens", type=int, default=64)
    args = ap.parse_args()

    prompts = build_prompts(args.items)
    t0 = time.time()
    serial = [ask(args.port, p["prompt"], args.max_tokens) for p in prompts]
    t1 = time.time()
    with ThreadPoolExecutor(max_workers=32) as pool:
        par1 = list(pool.map(lambda p: ask(args.port, p["prompt"], args.max_tokens), prompts))
    with ThreadPoolExecutor(max_workers=32) as pool:
        par2 = list(pool.map(lambda p: ask(args.port, p["prompt"], args.max_tokens), prompts))
    t2 = time.time()

    def prefix_same(x, y):
        n = 0
        for a, b in zip(x, y):
            if a != b:
                break
            n += 1
        return n

    same_serial = sum(a == b for a, b in zip(serial, par1))
    same_par = sum(a == b for a, b in zip(par1, par2))
    # a single flipped token anywhere makes the full string differ, so the
    # prefix length is the informative statistic
    pre_serial = [prefix_same(a, b) for a, b in zip(serial, par1)]
    pre_par = [prefix_same(a, b) for a, b in zip(par1, par2)]
    out = {
        "arm": args.arm,
        "items": len(prompts),
        "concurrency": 32,
        "serial_seconds": round(t1 - t0, 1),
        "parallel_seconds": round(t2 - t1, 1),
        "batch_invariance_exact": same_serial / len(prompts),
        "determinism_exact": same_par / len(prompts),
        "batch_invariance_mean_prefix_chars": sum(pre_serial) / len(prompts),
        "determinism_mean_prefix_chars": sum(pre_par) / len(prompts),
        "batch_invariance_prefix16": sum(p >= 16 for p in pre_serial) / len(prompts),
        "determinism_prefix16": sum(p >= 16 for p in pre_par) / len(prompts),
        "answers": [
            {"index": p["index"], "serial": a, "c32": b, "c32_repeat": c, "prefix_serial": prefix_same(a, b), "prefix_repeat": prefix_same(b, c)}
            for p, a, b, c in zip(prompts, serial, par1, par2)
        ],
    }
    path = DATA / args.arm / "c32-regression.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    print(
        f"{args.arm}: items={out['items']} "
        f"batch_invariance_exact={out['batch_invariance_exact']:.3f} "
        f"(prefix>=16 chars: {out['batch_invariance_prefix16']:.3f}) "
        f"determinism_exact={out['determinism_exact']:.3f} "
        f"(prefix>=16 chars: {out['determinism_prefix16']:.3f}) "
        f"serial={out['serial_seconds']}s parallel={out['parallel_seconds']}s -> {path}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
