#!/usr/bin/env python3
"""Run one protocol-aligned GPQA Diamond arm on the frozen 198 saved cases.

Arm A audits the live llama.cpp Jinja-rendered prompt/token IDs. SGLang arms
render/tokenize with the deployed Gemma tokenizer and must exactly match A's
saved per-item IDs before making any generation request.
"""

import argparse
import concurrent.futures
import hashlib
import json
import pathlib
import re
import subprocess
import time

import requests
from lm_eval.filters.extraction import MultiChoiceRegexFilter

STOP = ["</s>"]
WORKERS = 16


def stream_rows(path):
    text = pathlib.Path(path).read_text()
    decoder = json.JSONDecoder()
    pos = 0
    out = []
    while pos < len(text):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos == len(text):
            break
        row, pos = decoder.raw_decode(text, pos)
        out.append(row)
    return out


def load_cases(source_a, source_b, source_c):
    parsed = []
    for path in (source_a, source_b, source_c):
        rows = stream_rows(path)
        grouped = {}
        for row in rows:
            grouped.setdefault(int(row["doc_id"]), []).append(row)
        if len(grouped) != 198 or any(len(v) != 2 for v in grouped.values()):
            raise ValueError(f"invalid GPQA sample stream {path}: {len(grouped)} docs")
        parsed.append({k: v[-1] for k, v in grouped.items()})
    A, B, C = parsed
    if A.keys() != B.keys() or A.keys() != C.keys():
        raise ValueError("the preserved GPQA item keys differ across original arms")
    cases = []
    for doc_id in sorted(A):
        a, b, c = A[doc_id], B[doc_id], C[doc_id]
        if not (a["doc"] == b["doc"] == c["doc"]):
            raise ValueError(f"GPQA document/option order differs at {doc_id}")
        if not (a["target"] == b["target"] == c["target"]):
            raise ValueError(f"GPQA target differs at {doc_id}")
        arg = a["arguments"]["gen_args_0"]["arg_0"]
        if not isinstance(arg, list) or len(arg) != 1:
            raise ValueError(f"A sample does not preserve one chat message at {doc_id}")
        messages = json.loads(arg[0])
        if len(messages) != 1 or messages[0].get("role") != "user":
            raise ValueError(f"unexpected saved A GPQA chat history at {doc_id}")
        cases.append(
            {
                "key": ["gpqa_diamond", doc_id],
                "doc_id": doc_id,
                "messages": messages,
                "target": a["target"],
                "doc": a["doc"],
            }
        )
    return cases


def digest_keys(cases):
    return hashlib.sha256(
        json.dumps([c["key"] for c in cases], separators=(",", ":")).encode()
    ).hexdigest()


def tokenize_a(session, base, messages):
    r = session.post(
        base + "/apply-template",
        json={"messages": messages, "chat_template_kwargs": {"enable_thinking": False}},
        timeout=120,
    )
    r.raise_for_status()
    rendered = r.json()["prompt"]
    r = session.post(
        base + "/tokenize", json={"content": rendered, "add_special": True}, timeout=120
    )
    r.raise_for_status()
    ids = r.json()["tokens"]
    if ids and isinstance(ids[0], list):
        if len(ids) != 1:
            raise ValueError("unexpected batched llama token IDs")
        ids = ids[0]
    return rendered, ids


def tokenize_sglang(tokenizer, messages):
    rendered = tokenizer.apply_chat_template(
        messages, tokenize=False, enable_thinking=False, add_generation_prompt=True
    )
    ids = tokenizer.encode(rendered, add_special_tokens=True)
    if (
        rendered.startswith("<bos>")
        and len(ids) > 1
        and ids[1] == tokenizer.bos_token_id
    ):
        del ids[1]
    return rendered, ids


def score_many(rows, cases):
    scorer = MultiChoiceRegexFilter(
        regex_pattern=r"(\([A-Z]\))",
        group_select=-1,
        ignore_case=True,
        ignore_punctuation=True,
    )
    texts = [[row["text"]] for row in rows]
    docs = [case["doc"] for case in cases]
    return [x[0] for x in scorer.apply(texts, docs)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arm", choices=["a", "b", "c"], required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--source-a", required=True)
    p.add_argument("--source-b", required=True)
    p.add_argument("--source-c", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--reference-prompts", default="")
    a = p.parse_args()
    base = a.base_url.rstrip("/")
    session = requests.Session()
    cases = load_cases(a.source_a, a.source_b, a.source_c)
    expected_digest = ""
    if a.arm == "a":
        if a.reference_prompts:
            raise ValueError("A creates prompt reference; it must not consume one")
        token_rows = []
        for i, case in enumerate(cases):
            rendered, ids = tokenize_a(session, base, case["messages"])
            token_rows.append(
                {
                    "index": i,
                    "key": case["key"],
                    "prompt_ids": ids,
                    "prompt_tokens": len(ids),
                    "rendered_prompt": rendered,
                }
            )
            if i % 33 == 0:
                print(f"live-tokenized A {i}/198", flush=True)
    else:
        if not a.reference_prompts:
            raise ValueError("B/C require A's live token-ID reference")
        ref = [
            json.loads(line)
            for line in pathlib.Path(a.reference_prompts).read_text().splitlines()
            if line
        ]
        if len(ref) != 198 or [r["key"] for r in ref] != [c["key"] for c in cases]:
            raise ValueError(
                "A prompt reference is not the same ordered 198-item fixture"
            )
        expected_digest = hashlib.sha256(
            pathlib.Path(a.reference_prompts).read_bytes()
        ).hexdigest()
        from transformers.models.gemma.tokenization_gemma import GemmaTokenizer

        tokenizer = GemmaTokenizer.from_pretrained(
            "/data/sglang-hicache/gemma4-12b/model", trust_remote_code=True
        )
        tokenizer.add_bos_token = True
        token_rows = []
        for i, (case, refrow) in enumerate(zip(cases, ref, strict=True)):
            rendered, ids = tokenize_sglang(tokenizer, case["messages"])
            if ids != refrow["prompt_ids"]:
                raise ValueError(
                    f"live {a.arm} prompt IDs differ from A at doc {case['doc_id']} ({len(ids)} vs {len(refrow['prompt_ids'])})"
                )
            token_rows.append(
                {
                    "index": i,
                    "key": case["key"],
                    "prompt_ids": ids,
                    "prompt_tokens": len(ids),
                    "rendered_prompt": rendered,
                }
            )
            if i % 33 == 0:
                print(f"live-tokenized {a.arm.upper()} {i}/198", flush=True)

    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    prompt_file = out.with_name(f"{out.stem}-prompts.jsonl")
    prompt_file.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in token_rows)
    )
    prompt_hash = hashlib.sha256(prompt_file.read_bytes()).hexdigest()

    def generate(i):
        case = cases[i]
        req = {
            "model": "gemma4",
            "max_tokens": 1024,
            "messages": case["messages"],
            "temperature": 0,
            "stop": STOP,
            "seed": 0,
            "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        start = time.monotonic()
        response = session.post(base + "/v1/chat/completions", json=req, timeout=3600)
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage") or {}
        expected = token_rows[i]["prompt_tokens"]
        if int(usage.get("prompt_tokens", -1)) != expected:
            raise ValueError(
                f"server usage/prompt audit mismatch doc={case['doc_id']}: {usage} vs {expected}"
            )
        choice = data["choices"][0]
        text = choice.get("message", {}).get("content") or ""
        return {
            "index": i,
            "key": case["key"],
            "doc_id": case["doc_id"],
            "prompt_ids": token_rows[i]["prompt_ids"],
            "prompt_tokens": expected,
            "target": case["target"],
            "text": text,
            "finish_reason": choice.get("finish_reason"),
            "usage": usage,
            "elapsed_s": round(time.monotonic() - start, 3),
            "request": req,
            "response": data,
        }

    rows = [None] * len(cases)
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(generate, i): i for i in range(len(cases))}
        for done, future in enumerate(concurrent.futures.as_completed(futures), 1):
            row = future.result()
            rows[row["index"]] = row
            if done % 20 == 0:
                print(f"generated {a.arm.upper()} {done}/198", flush=True)
    if any(r is None for r in rows):
        raise ValueError("incomplete GPQA generation set")
    extracted = score_many(rows, cases)
    for row, answer in zip(rows, extracted, strict=True):
        row["strict_match"] = answer
        row["strict_correct"] = answer.casefold() == row["target"].casefold()
    correct = sum(r["strict_correct"] for r in rows)
    manifest = {
        "arm": a.arm,
        "max_tokens": 1024,
        "protocol": "T021.2 common chat-completions GPQA Diamond; exact saved A messages",
        "n": 198,
        "workers": WORKERS,
        "seed": 0,
        "temperature": 0,
        "generation_budget_tokens": 1024,
        "stop": STOP,
        "thinking": False,
        "scorer": "installed lm_eval MultiChoiceRegexFilter: pattern (\\([A-Z]\\)), group_select=-1, ignore_case=True, ignore_punctuation=True; exact-match case/punctuation-insensitive",
        "fixture_keys_sha256": digest_keys(cases),
        "prompt_ids_source": "live llama.cpp apply-template + tokenize(add_special=true)"
        if a.arm == "a"
        else "live local GemmaTokenizer chat-template; exact itemwise match to A live prompt IDs",
        "prompt_ids_match_a": True if a.arm == "a" else True,
        "a_prompt_reference_sha256": expected_digest if a.arm != "a" else None,
        "prompt_file": str(prompt_file),
        "prompt_file_sha256": prompt_hash,
        "strict_correct": correct,
        "accuracy": correct / 198,
        "finish_reasons": {
            str(k): sum(r["finish_reason"] == k for r in rows)
            for k in sorted({r["finish_reason"] for r in rows}, key=str)
        },
    }
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(
        json.dumps({"manifest": manifest, "rows": rows}, ensure_ascii=False, indent=2)
        + "\n"
    )
    tmp.replace(out)
    print(json.dumps(manifest, indent=2), flush=True)


if __name__ == "__main__":
    main()
