#!/usr/bin/env python3
"""T021.2 unified official chat-route evaluation for a frozen per-item fixture.

Run against an already-started A or C service. Each arm independently renders
and tokenizes its live chat prompt before generation; result records preserve the
actual prompt IDs, response and official strict scoring outcome.
"""

import argparse
import concurrent.futures
import hashlib
import json
import pathlib
import re
import time

import requests

STOP = ["Question:"]
PATTERN = re.compile(r"answer is \(?([ABCDEFGHIJ])\)?")


def load_cases(root, frozen_fixture=None):
    if frozen_fixture:
        fixture = json.loads(pathlib.Path(frozen_fixture).read_text())
        cases = []
        seen = set()
        if not str(fixture["metadata"].get("fewshot_prefix_source", "")).startswith("exact contemporaneous official A lm_eval"):
            raise SystemExit("fixture lacks verified official A five-shot prefix provenance")
        for row in fixture["cases"]:
            key = tuple(row["key"])
            if key in seen:
                raise SystemExit(f"duplicate frozen case key: {key}")
            seen.add(key)
            cases.append({"key": list(key), "messages": row["messages"], "target": row["target"], "doc": row["doc"]})
        if len(cases) != 4200:
            raise SystemExit(f"expected frozen 4200 cases, got {len(cases)}")
        counts = {}
        for case in cases:
            counts[case["key"][0]] = counts.get(case["key"][0], 0) + 1
        if sorted(counts.values()) != [300] * 14:
            raise SystemExit(f"frozen fixture subject counts invalid: {counts}")
        return cases
    out = {}
    for arm in ("a", "c"):
        files = pathlib.Path(
            root, f"protocol-corrected-official-pair-{arm}/lm_eval/gemma4"
        ).glob("samples_mmlu_pro_*.jsonl")
        rows = {}
        for path in files:
            for line in path.open():
                row = json.loads(line)
                key = (row["doc"]["category"], int(row["doc_id"]))
                messages = (
                    json.loads(row["arguments"]["gen_args_0"]["arg_0"][0])
                    if arm == "a"
                    else None
                )
                rows[key] = (row, messages)
        out[arm] = rows
    if (
        len(out["a"]) != 840
        or len(out["c"]) != 840
        or out["a"].keys() != out["c"].keys()
    ):
        raise SystemExit(f"fixture mismatch A={len(out['a'])} C={len(out['c'])}")
    cases = []
    for key in sorted(out["a"]):
        ar, messages = out["a"][key]
        cr = out["c"][key][0]
        if ar["doc"] != cr["doc"] or ar["target"] != cr["target"]:
            raise SystemExit(f"underlying fixture mismatch {key}")
        gen_kwargs = ar["arguments"]["gen_args_0"]["arg_1"]
        if gen_kwargs != {"until": ["Question:"], "max_gen_toks": 1024, "do_sample": False, "temperature": 0}:
            raise SystemExit(f"unexpected frozen task generation kwargs {key}: {gen_kwargs}")
        cases.append(
            {
                "key": [key[0], key[1]],
                "messages": messages,
                "target": ar["target"],
                "doc": ar["doc"],
            }
        )
    return cases


def load_native_prompt_ids(cases_file):
    data = json.loads(pathlib.Path(cases_file).read_text())
    prompts = {}
    for row in data["cases"]:
        subject, doc_id = row["key"].rsplit(":", 1)
        if subject == "computer":
            subject = "computer science"
        prompts[(subject, int(doc_id))] = row["prompt_ids_off"]
    return prompts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arm", choices=["a", "c"], required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--cases-root", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--phase", choices=["tokenize", "generate"], required=True)
    p.add_argument("--fixture", default="")
    p.add_argument("--prompt-ids", default="")
    a = p.parse_args()
    cases = load_cases(a.cases_root, a.fixture or None)
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    print(f"loaded frozen cases arm={a.arm} phase={a.phase} n={len(cases)} workers={a.workers}", flush=True)
    s = requests.Session()
    base = a.base_url.rstrip("/")
    if a.prompt_ids:
        raise SystemExit("pre-saved prompt IDs are prohibited for independent live-template audit")
    tokenized = []
    for i, case in enumerate(cases):
        if a.arm == "a":
            applied = s.post(
                base + "/apply-template",
                json={"messages": case["messages"], "chat_template_kwargs": {"enable_thinking": False}},
                timeout=120,
            )
            applied.raise_for_status()
            rendered = applied.json()["prompt"]
            tok = s.post(
                base + "/tokenize",
                json={"content": rendered, "add_special_tokens": False},
                timeout=120,
            )
            tok.raise_for_status()
            ids = tok.json()["tokens"]
        else:
            tok = s.post(
                base + "/v1/tokenize",
                json={
                    "model": "gemma4",
                    "messages": case["messages"],
                    "chat_template_kwargs": {"enable_thinking": False},
                    "add_special_tokens": False,
                },
                timeout=120,
            )
            tok.raise_for_status()
            ids = tok.json()["tokens"]
            rendered = tok.json().get("prompt")
        if ids and isinstance(ids[0], list):
            if len(ids) != 1:
                raise SystemExit(f"unexpected token batch at {i}")
            ids = ids[0]
        tokenized.append(
            {
                "index": i,
                "key": case["key"],
                "prompt_ids": ids,
                "prompt_tokens": len(ids),
                "rendered_prompt": rendered,
            }
        )
        if i % 100 == 0:
            print(f"tokenized {a.arm} {i}/{len(cases)}", flush=True)
    token_file = out.with_name(f"{out.stem}-prompts.jsonl")
    token_file.write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in tokenized)
    )
    manifest = {
        "arm": a.arm,
        "phase": a.phase,
        "base_url": base,
        "n": len(cases),
        "fixture_path": a.fixture or "shared840-official-samples",
        "source_head": __import__("subprocess").check_output(["git", "-C", "/home/ubuntu/workspaces/3rdparty/sglang-hicache", "rev-parse", "HEAD"], text=True).strip(),
        "workers": a.workers,
        "seed": 0,
        "temperature": 0,
        "max_tokens": 1024,
        "stop": STOP,
        "official_strict_regex": PATTERN.pattern,
        "thinking": False,
        "prompt_ids_source": "independently-rendered-and-tokenized-on-each-live-engine",
        "fixture_keys_sha256": hashlib.sha256(
            json.dumps([c["key"] for c in cases], separators=(",", ":")).encode()
        ).hexdigest(),
        "request_order_sha256": hashlib.sha256(
            json.dumps([c["key"] for c in cases], separators=(",", ":")).encode()
        ).hexdigest(),
        "prompt_ids_file": str(token_file),
        "prompt_ids_file_sha256": hashlib.sha256(token_file.read_bytes()).hexdigest(),
    }
    if a.phase == "tokenize":
        out.write_text(json.dumps(manifest, indent=2) + "\n")
        print(json.dumps(manifest, indent=2))
        return

    def request(item):
        i, case, prompt = item
        payload = {
            "model": "gemma4",
            "messages": case["messages"],
            "temperature": 0,
            "max_tokens": 1024,
            "stop": STOP,
            "seed": 0,
            "stream": False,
            "return_tokens": True,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        t0 = time.monotonic()
        r = requests.post(base + "/v1/chat/completions", json=payload, timeout=3600)
        r.raise_for_status()
        response = r.json()
        if not response.get("usage") or int(response["usage"].get("prompt_tokens", -1)) != prompt["prompt_tokens"]:
            raise RuntimeError(
                f"server consumed a different prompt-token count at {case['key']}: "
                f"audited={prompt['prompt_tokens']} usage={response.get('usage')}"
            )
        choice = response["choices"][0]
        text = choice.get("message", {}).get("content") or ""
        if "completion_tokens" not in response.get("usage", {}):
            raise RuntimeError(f"missing completion token usage at {case['key']}")
        matches = PATTERN.findall(text)
        extracted = matches[-1] if matches else None
        manifest_row = {
            "index": i,
            "key": case["key"],
            "prompt_ids": prompt["prompt_ids"],
            "prompt_tokens": prompt["prompt_tokens"],
            "target": case["target"],
            "text": text,
            "strict_match": extracted,
            "strict_correct": extracted == case["target"],
            "actual_completion_tokens": int(response["usage"]["completion_tokens"]),
            "returned_token_ids": choice.get("token_ids"),
            "finish_reason": choice.get("finish_reason"),
            "usage": response.get("usage"),
            "elapsed_s": round(time.monotonic() - t0, 3),
            "request": payload,
            "response": response,
        }
        return manifest_row

    ordered = [(i, case, tokenized[i]) for i, case in enumerate(cases)]
    rows = [None] * len(ordered)
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        futures = [pool.submit(request, item) for item in ordered]
        for n, future in enumerate(concurrent.futures.as_completed(futures), 1):
            row = future.result()
            rows[row["index"]] = row
            if n % 50 == 0:
                print(f"generated {a.arm} {n}/{len(cases)}", flush=True)
    if any(r is None for r in rows) or len({tuple(r["key"]) for r in rows}) != len(cases):
        raise SystemExit("incomplete or duplicate generation result rows")
    correct = sum(r["strict_correct"] for r in rows)
    manifest.update(
        {
            "strict_correct": correct,
            "strict_accuracy": correct / len(cases),
            "finish_reasons": {
                k: sum(r["finish_reason"] == k for r in rows)
                for k in sorted({r["finish_reason"] for r in rows})
            },
        }
    )
    temporary = out.with_suffix(out.suffix + ".tmp")
    temporary.write_text(
        json.dumps({"manifest": manifest, "rows": rows}, ensure_ascii=False, indent=2)
        + "\n"
    )
    temporary.replace(out)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
