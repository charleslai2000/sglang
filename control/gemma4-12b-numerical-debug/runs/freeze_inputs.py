#!/usr/bin/env python3
"""Freeze exact T021 MMLU-Pro prompts and token IDs for the selected 16 cases."""

import argparse, hashlib, json
from pathlib import Path
from transformers import AutoTokenizer

p = argparse.ArgumentParser()
p.add_argument(
    "--selected", default="/data/sglang-hicache/gemma4-12b/runs/t0211/selected-16.json"
)
p.add_argument(
    "--out", default="/data/sglang-hicache/gemma4-12b/runs/t0211/fixed-inputs.json"
)
p.add_argument("--tokenizer", default="/data/sglang-hicache/gemma4-12b/model")
a = p.parse_args()
tok = AutoTokenizer.from_pretrained(a.tokenizer, trust_remote_code=True)
data = json.loads(Path(a.selected).read_text())
fixed = []
for row in data["items"]:
    messages = json.loads(row["prompt_a_messages_json"][0])
    text = tok.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
    )
    ids = tok(text, add_special_tokens=False).input_ids
    # T021 lm_eval sends the same prefill ending as A's message-rendering path;
    # arg_0 hashes differ only because arm A stores its messages structurally.
    for label in ("b", "c"):
        expected = tok(
            row[f"prompt_{label}_rendered"], add_special_tokens=False
        ).input_ids
        if ids != expected:
            raise SystemExit(
                f"{row['subject']}/{row['doc_id']}: {label} token IDs differ"
            )
    row["prompt_text"] = text
    row["input_ids"] = ids
    row["prompt_token_count"] = len(ids)
    fixed.append(
        {
            "subject": row["subject"],
            "doc_id": row["doc_id"],
            "question_id": row["question_id"],
            "prompt_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "token_ids": ids,
        }
    )
Path(a.selected).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
Path(a.out).write_text(
    json.dumps(
        {
            "tokenizer": a.tokenizer,
            "source": "T021 messages rerendered with official lm_eval chat-template contract; IDs checked against both SGLang rendered prompts",
            "items": fixed,
        },
        indent=2,
    )
    + "\n"
)
print(
    f"PASS {len(fixed)} exact prompts; subjects={len({r['subject'] for r in fixed})}; tokens={sum(len(r['token_ids']) for r in fixed)}"
)
