#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T021 — run one RULER (task, length) cell against one arm.

Prompts: the RULER item `input` (generated with RULER's own prepare.py and
`--model_template_type base`), wrapped in the model's chat template with
`enable_thinking=False`, i.e. the same rendering the lm_eval cells use.
Decoding: greedy, `tokens_to_generate` from RULER's own task config, stop at the
turn terminator.

    ruler_run.py --arm c --port 31901 --length 8192 --task niah_single_1 [--concurrency 8]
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
RULER_DATA = DATA / "ruler-data"
TOK = "/data/sglang-hicache/gemma4-12b/model"

# RULER's own generation budgets (scripts/data/synthetic/constants.py).
TOKENS_TO_GENERATE = {
    "niah": 128,
    # RULER's default budget for vt is 30 tokens. Gemma4 restates the answer
    # prefix ("According to the chain(s) ... they") and is cut off before the
    # variable list, which zeroes the metric for every arm; the budget is raised
    # identically for all arms and the deviation is reported.
    "variable_tracking": 96,
    "common_words_extraction": 120,
    "freq_words_extraction": 50,
    "qa": 32,
}
TASK_FAMILY = {
    "niah_single_1": "niah",
    "niah_single_2": "niah",
    "niah_single_3": "niah",
    "niah_multikey_1": "niah",
    "niah_multikey_2": "niah",
    "niah_multivalue": "niah",
    "niah_multiquery": "niah",
    "vt": "variable_tracking",
    "cwe": "common_words_extraction",
    "fwe": "freq_words_extraction",
    "qa_1": "qa",
    "qa_2": "qa",
}


def render(tok, text):
    return tok.apply_chat_template(
        [{"role": "user", "content": text}],
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False,
    )


def one(session, url, prompt, max_tokens):
    for attempt in range(5):
        try:
            r = session.post(
                url,
                json={
                    "model": "gemma4",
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
            out = r.json()
            return (
                out["choices"][0]["text"],
                out.get("usage", {}).get("prompt_tokens", -1),
                out.get("usage", {}).get("completion_tokens", -1),
            )
        except Exception as exc:  # noqa: BLE001
            if attempt == 4:
                return f"__ERROR__ {type(exc).__name__}: {exc}", -1, -1
            time.sleep(2 * (attempt + 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--length", type=int, required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    items = [
        json.loads(l)
        for l in (RULER_DATA / str(args.length) / args.task / "validation.jsonl")
        .read_text()
        .splitlines()
        if l.strip()
    ]
    if args.limit:
        items = items[: args.limit]
    tok = AutoTokenizer.from_pretrained(TOK, trust_remote_code=True)
    max_tokens = TOKENS_TO_GENERATE[TASK_FAMILY[args.task]]

    outdir = DATA / args.arm / "ruler"
    outdir.mkdir(parents=True, exist_ok=True)
    out_path = outdir / f"{args.task}.{args.length}.jsonl"
    url = f"http://127.0.0.1:{args.port}/v1/completions"

    session = requests.Session()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [
            pool.submit(one, session, url, render(tok, it["input"]), max_tokens)
            for it in items
        ]
        rows = []
        for it, fut in zip(items, futures):
            pred, ptok, ctok = fut.result()
            rows.append(
                {
                    "index": it["index"],
                    "pred": pred,
                    "outputs": it["outputs"],
                    "prompt_tokens": ptok,
                    "completion_tokens": ctok,
                }
            )
    with out_path.open("w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    errs = sum(1 for r in rows if r["pred"].startswith("__ERROR__"))
    print(
        f"{args.arm} {args.task}@{args.length}: {len(rows)} items, {errs} errors, "
        f"mean prompt tokens "
        f"{sum(r['prompt_tokens'] for r in rows) / max(len(rows), 1):.0f} -> {out_path}"
    )
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
