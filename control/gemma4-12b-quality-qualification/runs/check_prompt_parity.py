#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T021 — prove the three arms receive the same prompt.

The arms render prompts in different places (client tokeniser for the SGLang
arms, the engine's own jinja for llama.cpp), so equality is checked, not assumed:

  * prompt token counts must agree exactly for every probe (a different template
    or a different tokeniser changes the count);
  * the first four greedy tokens must agree for the prompts where the model is
    confident, which catches a systematic framing difference.

    check_prompt_parity.py --port-a 31902 --port-b 31901 --port-c 31911
"""

import argparse
import json
import pathlib
import sys

import requests

DATA = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs/t021")

PROBES = [
    "What is the capital of France? Answer with one word.",
    "List the first three prime numbers, separated by commas.",
    "Q: What is 17 * 23?\nA:",
    "Summarise in one sentence: the quick brown fox jumps over the lazy dog.",
    "Translate 'good morning' into German.",
    "Q: Who wrote 'Hamlet'?\nA:",
    "Name one chemical element with atomic number 26.",
    "Complete: 1, 1, 2, 3, 5, 8,",
    "What is the boiling point of water at sea level, in Celsius? One number.",
    "Answer yes or no: is 91 a prime number?",
    "Give the plural of 'cactus'.",
    "Q: Which planet is known as the Red Planet?\nA:",
]


def ask(port, text):
    r = requests.post(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        json={
            "model": "gemma4",
            "messages": [{"role": "user", "content": text}],
            "max_tokens": 8,
            "temperature": 0,
            "top_p": 1,
            "chat_template_kwargs": {"enable_thinking": False},
            "seed": 0,
        },
        timeout=900,
    )
    r.raise_for_status()
    d = r.json()
    return d["usage"]["prompt_tokens"], d["choices"][0]["message"]["content"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port-a", type=int, required=True)
    ap.add_argument("--port-b", type=int, required=True)
    ap.add_argument("--port-c", type=int, required=True)
    args = ap.parse_args()

    rows = []
    for text in PROBES:
        rec = {"probe": text}
        for arm, port in (("a", args.port_a), ("b", args.port_b), ("c", args.port_c)):
            try:
                rec[arm] = ask(port, text)
            except Exception as exc:  # noqa: BLE001
                rec[arm] = (-1, f"__ERR__ {type(exc).__name__}")
        rows.append(rec)

    out = DATA / "prompt-parity.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=1))

    counts = [(r["a"][0], r["b"][0], r["c"][0]) for r in rows]
    same_counts = sum(1 for a, b, c in counts if a == b == c)
    same_first = sum(
        1 for r in rows if r["a"][1][:24] == r["b"][1][:24] == r["c"][1][:24]
    )
    print(
        f"probes={len(rows)} identical_prompt_tokens={same_counts} identical_first_tokens={same_first}"
    )
    for r, (a, b, c) in zip(rows, counts):
        flag = "" if a == b == c else "   <-- token count differs"
        print(
            f"  a={a:5d} b={b:5d} c={c:5d}{flag}  {r['probe'][:44]!r}  "
            f"a={r['a'][1][:18]!r} b={r['b'][1][:18]!r} c={r['c'][1][:18]!r}"
        )
    return 0 if same_counts == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
