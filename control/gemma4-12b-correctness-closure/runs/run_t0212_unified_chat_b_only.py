#!/usr/bin/env python3
"""Protocol-aligned B-only shared-840 MMLU-Pro run; preserves live prompt audit."""

import argparse, concurrent.futures, hashlib, json, pathlib, re, time
import requests

STRICT = re.compile(r"answer is \(?([ABCDEFGHIJ])\)?")


def read_rows(path):
    d = json.loads(pathlib.Path(path).read_text())
    assert d["manifest"]["n"] == 840 and d["manifest"]["workers"] == 8
    return {tuple(x["key"]): x for x in d["rows"]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--source-a", required=True)
    p.add_argument("--source-c", required=True)
    a = p.parse_args()
    assert a.workers == 8
    A = read_rows(a.source_a)
    C = read_rows(a.source_c)
    assert A.keys() == C.keys() and len(A) == 840
    for k in A:
        assert A[k]["request"]["messages"] == C[k]["request"]["messages"]
        assert A[k]["target"] == C[k]["target"]
        assert A[k]["request"]["temperature"] == C[k]["request"]["temperature"] == 0
        assert A[k]["request"]["max_tokens"] == C[k]["request"]["max_tokens"] == 1024
        assert A[k]["request"]["seed"] == C[k]["request"]["seed"] == 0
        assert A[k]["request"]["stop"] == C[k]["request"]["stop"] == ["Question:"]
        assert (
            A[k]["request"]["chat_template_kwargs"]
            == C[k]["request"]["chat_template_kwargs"]
            == {"enable_thinking": False}
        )
    sess = requests.Session()
    base = a.base_url.rstrip("/")
    tokenizer = None
    from transformers.models.gemma.tokenization_gemma import GemmaTokenizer

    tokenizer = GemmaTokenizer.from_pretrained(
        "/data/sglang-hicache/gemma4-12b/model", trust_remote_code=True
    )
    tokenizer.add_bos_token = True
    prompts = []
    keys = sorted(A)
    for i, k in enumerate(keys):
        messages = A[k]["request"]["messages"]
        rendered = tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            enable_thinking=False,
            add_generation_prompt=True,
        )
        ids = tokenizer.encode(rendered, add_special_tokens=True)
        if (
            rendered.startswith("<bos>")
            and len(ids) > 1
            and ids[1] == tokenizer.bos_token_id
        ):
            del ids[1]
        # A and C saved live IDs are the expected common-chat fixture; enforce parity.
        assert ids == A[k]["prompt_ids"] == C[k]["prompt_ids"], (
            k,
            len(ids),
            len(A[k]["prompt_ids"]),
            len(C[k]["prompt_ids"]),
        )
        prompts.append(
            {
                "index": i,
                "key": list(k),
                "prompt_ids": ids,
                "prompt_tokens": len(ids),
                "rendered_prompt": rendered,
            }
        )
        if i % 100 == 0:
            print(f"live-tokenized {i}/840", flush=True)
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pf = out.with_name("prompts.jsonl")
    pf.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in prompts))
    prompt_digest = hashlib.sha256(pf.read_bytes()).hexdigest()

    def one(i, k):
        src = A[k]
        req = {
            "model": "gemma4",
            "messages": src["request"]["messages"],
            "temperature": 0,
            "max_tokens": 1024,
            "stop": ["Question:"],
            "seed": 0,
            "stream": False,
            "return_tokens": True,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        t = time.monotonic()
        resp = sess.post(base + "/v1/chat/completions", json=req, timeout=3600)
        resp.raise_for_status()
        data = resp.json()
        usage = data.get("usage") or {}
        assert int(usage.get("prompt_tokens", -1)) == len(prompts[i]["prompt_ids"]), (
            k,
            usage,
            len(prompts[i]["prompt_ids"]),
        )
        text = data["choices"][0].get("message", {}).get("content") or ""
        matches = STRICT.findall(text)
        answer = matches[-1] if matches else None
        return {
            "index": i,
            "key": list(k),
            "prompt_ids": prompts[i]["prompt_ids"],
            "prompt_tokens": len(prompts[i]["prompt_ids"]),
            "target": src["target"],
            "text": text,
            "strict_match": answer,
            "strict_correct": answer == src["target"],
            "actual_completion_tokens": usage.get("completion_tokens"),
            "finish_reason": data["choices"][0].get("finish_reason"),
            "usage": usage,
            "elapsed_s": round(time.monotonic() - t, 3),
            "request": req,
            "response": data,
        }

    rows = [None] * 840
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        fs = {pool.submit(one, i, k): (i, k) for i, k in enumerate(keys)}
        for n, f in enumerate(concurrent.futures.as_completed(fs), 1):
            i, k = fs[f]
            rows[i] = f.result()
            if n % 50 == 0:
                print(f"generated {n}/840", flush=True)
    assert (
        all(x is not None for x in rows) and len({tuple(x["key"]) for x in rows}) == 840
    )
    ok = sum(x["strict_correct"] for x in rows)
    manifest = {
        "arm": "b",
        "protocol": "unified chat shared-840; B-only selective completion",
        "n": 840,
        "workers": 8,
        "seed": 0,
        "temperature": 0,
        "max_tokens": 1024,
        "stop": ["Question:"],
        "thinking": False,
        "strict_regex": STRICT.pattern,
        "source_a": a.source_a,
        "source_c": a.source_c,
        "repo_head": "e57afa2289b8b1a04f88f588c5cd5f6727ba83bb",
        "compute_profile": "stock GGUF, FP8 E5M2, optimization switches off",
        "fixture_keys_sha256": hashlib.sha256(
            json.dumps([list(k) for k in keys], separators=(",", ":")).encode()
        ).hexdigest(),        "prompt_audit": str(pf),
        "prompt_audit_sha256": prompt_digest,
        "live_template_tokenizer": "GemmaTokenizer exact local model artifact, add_bos_token=True; usage checked for every request",
        "prompt_ids_match_reused_A_C": True,
        "strict_correct": ok,
        "accuracy": ok / 840,
        "finish_reasons": {
            str(x): sum(r["finish_reason"] == x for r in rows)
            for x in sorted({r["finish_reason"] for r in rows}, key=str)
        },
    }
    temp = out.with_suffix(".json.tmp")
    temp.write_text(
        json.dumps({"manifest": manifest, "rows": rows}, ensure_ascii=False, indent=2)
        + "\n"
    )
    temp.replace(out)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
