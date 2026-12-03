#!/usr/bin/env python3
"""Freeze official T021 sample prompts as token IDs for native API comparisons."""

import argparse, glob, hashlib, json, pathlib, re
from transformers import AutoTokenizer

ROOT = pathlib.Path("/data/sglang-hicache/gemma4-12b/runs")
TOK = "/data/sglang-hicache/gemma4-12b/model"
CROSS = ROOT / "t0212/shared840-extraction-cross-tab.json"
OUT_DEFAULT = ROOT / "t0212/protocol-cases.json"
STOP_TEXT = ["Question:", "<turn|>"]


def read_sample(arm, key):
    subject, did = key.rsplit(":", 1)
    pattern = str(
        ROOT
        / "t021"
        / arm
        / "lm-eval"
        / f"t021-{arm}-mmlu_pro"
        / "**"
        / f"samples_mmlu_pro_{subject}_*.jsonl"
    )
    if subject == "computer":
        pattern = str(
            ROOT
            / "t021"
            / arm
            / "lm-eval"
            / f"t021-{arm}-mmlu_pro"
            / "**"
            / "samples_mmlu_pro_computer_science_*.jsonl"
        )
    found = []
    for path in glob.glob(pattern, recursive=True):
        for line in open(path):
            x = json.loads(line)
            if int(x["doc_id"]) == int(did):
                found.append(x)
    if len(found) != 1:
        raise RuntimeError(f"{arm} {key}: {len(found)} records")
    return found[0]


def messages_from_a(sample):
    raw = sample["arguments"]["gen_args_0"]["arg_0"][0]
    return json.loads(raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--limit", type=int, default=32)
    ap.add_argument("--mode", choices=["no-answer", "all"], default="no-answer")
    a = ap.parse_args()
    cross = json.load(open(CROSS))
    tok = AutoTokenizer.from_pretrained(TOK, trust_remote_code=True)
    keys = []
    for k, v in cross["items"].items():
        if a.mode == "all" or (
            v["strict_pair"] == [True, False] and v["C"]["terminal_letter"] is None
        ):
            keys.append(k)
    # Spread selected cases deterministically across subject and response-size strata.
    by = {}
    for k in keys:
        by.setdefault(k.split(":")[0], []).append(k)
    for s in by:
        by[s].sort(
            key=lambda k: (
                cross["items"][k]["C"]["response_chars"],
                int(k.split(":")[1]),
            )
        )
    chosen = []
    if a.limit >= len(keys):
        chosen = sorted(keys)
    else:
        subjects = sorted(by)
        for i in range(a.limit):
            sub = subjects[i % len(subjects)]
            rows = by[sub]
            pos = round(
                (i // len(subjects))
                * (len(rows) - 1)
                / max(1, (a.limit - 1) // len(subjects))
            )
            key = rows[min(pos, len(rows) - 1)]
            if key not in chosen:
                chosen.append(key)
        # Fill collisions by deterministic evenly spaced scan.
        for k in sorted(keys):
            if len(chosen) >= a.limit:
                break
            if k not in chosen:
                chosen.append(k)
    rows = []
    for k in chosen:
        subject, did = k.rsplit(":", 1)
        c = read_sample("c", k)
        aa = read_sample("a", k)
        c_prompt = c["arguments"]["gen_args_0"]["arg_0"]
        a_messages = messages_from_a(aa)
        prompt_off = tok.apply_chat_template(
            a_messages,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        ids_off = tok(prompt_off, add_special_tokens=False).input_ids
        ids_c = tok(c_prompt, add_special_tokens=False).input_ids
        if ids_off != ids_c:
            raise RuntimeError(
                f"{k}: A-rendered and C-saved prompt IDs mismatch ({len(ids_off)} vs {len(ids_c)})"
            )
        prompt_on = tok.apply_chat_template(
            a_messages, tokenize=False, add_generation_prompt=True, enable_thinking=True
        )
        ids_on = tok(prompt_on, add_special_tokens=False).input_ids
        rows.append(
            {
                "key": k,
                "subject": subject,
                "doc_id": int(did),
                "question_id": c["doc"]["question_id"],
                "target": c["target"],
                "strict_pair": [
                    bool(float(aa.get("exact_match") or 0)),
                    bool(float(c.get("exact_match") or 0)),
                ],
                "prompt_ids_off": ids_off,
                "prompt_sha256_off": hashlib.sha256(prompt_off.encode()).hexdigest(),
                "prompt_ids_on": ids_on,
                "prompt_sha256_on": hashlib.sha256(prompt_on.encode()).hexdigest(),
                "prompt_tokens_off": len(ids_off),
                "prompt_tokens_on": len(ids_on),
                "original_response_chars_C": len(c["resps"][0][0]),
                "original_response_tail_C": c["resps"][0][0][-240:],
            }
        )
    out = {
        "source": "Original official T021 A/C sample JSONL; A chat messages rendered with deployed HF tokenizer; exact A/C prompt ID parity checked. Thinking ON uses same messages and tokenizer toggle.",
        "tokenizer": TOK,
        "stop_text": STOP_TEXT,
        "cases": rows,
    }
    pathlib.Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {a.out} n={len(rows)} mode={a.mode}; prompt ID parity PASS")


if __name__ == "__main__":
    main()
