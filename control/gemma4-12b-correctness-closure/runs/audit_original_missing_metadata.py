#!/usr/bin/env python3
"""Read-only audit of original T021 C no-terminal samples and metadata retention."""

import argparse, glob, json, pathlib, re, collections
from transformers import AutoTokenizer

p = argparse.ArgumentParser()
p.add_argument("--cross-tab", required=True)
p.add_argument("--samples-root", required=True)
p.add_argument("--tokenizer", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
cross = json.load(open(a.cross_tab))["items"]
expected = {
    k: v
    for k, v in cross.items()
    if v["strict_pair"] == [True, False] and v["C"]["terminal_letter"] is None
}
tok = AutoTokenizer.from_pretrained(a.tokenizer, trust_remote_code=True)
found = {}
paths = glob.glob(a.samples_root + "/**/samples_mmlu_pro_*.jsonl", recursive=True)
for f in paths:
    for line in open(f):
        x = json.loads(line)
        sub = (
            x["doc"].get("category")
            or pathlib.Path(f).name.split("samples_mmlu_pro_")[1].split("_2026")[0]
        )
        sub = {"computer_science": "computer", "computer science": "computer"}.get(sub, sub)
        key = f"{sub}:{x['doc_id']}"
        if key not in expected:
            continue
        resp = x.get("resps") or []
        text = resp[0][0] if resp and resp[0] else ""
        arg = x.get("arguments", {}).get("gen_args_0", {})
        kwargs = arg.get("arg_1") if isinstance(arg, dict) else None
        request_prompt = arg.get("arg_0") if isinstance(arg, dict) else None
        actual_prompt_ids = (
            tok.encode(request_prompt, add_special_tokens=False)
            if isinstance(request_prompt, str)
            else None
        )
        # Preserve the full schema, but report only fields that actually exist.
        found[key] = {
            "file": f,
            "target": x.get("target"),
            "response_chars": len(text),
            "response_utf8_bytes": len(text.encode()),
            "tokenizer_reencode_count_estimate": len(
                tok.encode(text, add_special_tokens=False)
            ),
            "response_tail": text[-300:],
            "strict_filtered_response": (x.get("filtered_resps") or [None])[0],
            "strict_exact_match": x.get("exact_match"),
            "resps_schema": resp,
            "response_object_fields": sorted(resp[0][0].keys())
            if resp and isinstance(resp[0][0], dict)
            else [],
            "sample_fields": sorted(x),
            "generation_arguments": arg,
            "generation_kwargs": kwargs,
            "saved_prompt_token_count": len(actual_prompt_ids) if actual_prompt_ids is not None else None,
            "has_raw_response_metadata": False,
            "finish_reason": None,
            "matched_stop_string": None,
            "generated_token_ids": None,
            "reasoning_content": None,
        }
if set(found) != set(expected):
    raise SystemExit(
        f"found {len(found)} of expected {len(expected)}; missing={sorted(set(expected) - set(found))[:10]}"
    )
summary = {
    "expected_items": len(expected),
    "found_items": len(found),
    "raw_original_generation_ids_available": False,
    "raw_original_finish_reason_available": False,
    "raw_original_matched_stop_string_available": False,
    "raw_original_eos_id_available": False,
    "raw_original_reasoning_content_available": False,
    "stored_response_chars": {
        "min": min(x["response_chars"] for x in found.values()),
        "median": sorted(x["response_chars"] for x in found.values())[len(found) // 2],
        "max": max(x["response_chars"] for x in found.values()),
    },
    "saved_prompt_token_count": {
        "min": min(x["saved_prompt_token_count"] for x in found.values() if x["saved_prompt_token_count"] is not None),
        "median": sorted(x["saved_prompt_token_count"] for x in found.values() if x["saved_prompt_token_count"] is not None)[len(found) // 2],
        "max": max(x["saved_prompt_token_count"] for x in found.values() if x["saved_prompt_token_count"] is not None),
    },
    "reencoded_text_token_estimate": {
        "min": min(x["tokenizer_reencode_count_estimate"] for x in found.values()),
        "median": sorted(
            x["tokenizer_reencode_count_estimate"] for x in found.values()
        )[len(found) // 2],
        "max": max(x["tokenizer_reencode_count_estimate"] for x in found.values()),
    },
    "schema_fields": dict(
        collections.Counter(k for x in found.values() for k in x["sample_fields"])
    ),
    "items": found,
    "caveat": "Tokenizer re-encoding saved response text is not actual generated-token count: stop sequences may be stripped, special tokens may be normalized, and lm-eval drops raw finish metadata/reasoning_content.",
}
pathlib.Path(a.out).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
print(
    json.dumps(
        {k: v for k, v in summary.items() if k not in ("items", "schema_fields")},
        indent=2,
    )
)
