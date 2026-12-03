#!/usr/bin/env python3
"""Versioned T021.2 native A/C replay with exact IDs and aligned string-stop policy."""

import argparse, json, pathlib, re, time, requests

p = argparse.ArgumentParser()
p.add_argument("--arm", choices=["a", "c"], required=True)
p.add_argument("--port", type=int, required=True)
p.add_argument("--cases", required=True)
p.add_argument("--out", required=True)
p.add_argument("--modes", default="off,on")
p.add_argument("--budgets", default="1024,4096")
p.add_argument("--ignore-eos", action="store_true")
p.add_argument("--left-truncate-prompt", type=int, default=0, help="reproduce lm_eval tokenized API context window by keeping only last N prompt IDs")
a = p.parse_args()
cases = json.load(open(a.cases))["cases"]
sess = requests.Session()
rows = []
# The official MMLU-Pro regex is case sensitive and takes the first match.
strict_re = re.compile(r"answer is \(?([ABCDEFGHIJ])\)?")
for ci, case in enumerate(cases):
    for mode in a.modes.split(","):
        ids = case[f"prompt_ids_{mode}"]
        original_prompt_len = len(ids)
        if a.left_truncate_prompt:
            ids = ids[-a.left_truncate_prompt:]
        for budget in map(int, a.budgets.split(",")):
            stops = ["Question:", "<eos>"]
            if a.arm == "a":
                body = {
                    "prompt": ids,
                    "n_predict": budget,
                    "temperature": 0,
                    "top_k": 1,
                    "n_probs": 0,
                    "return_tokens": True,
                    "cache_prompt": False,
                    "id_slot": 0,
                    "stop": stops,
                    "ignore_eos": a.ignore_eos,
                }
                url = f"http://127.0.0.1:{a.port}/completion"
            else:
                body = {
                    "input_ids": ids,
                    "sampling_params": {
                        "temperature": 0,
                        "top_p": 1,
                        "max_new_tokens": budget,
                        "stop": stops,
                        "ignore_eos": a.ignore_eos,
                    },
                    "return_token_ids": True,
                    "return_logprob": False,
                }
                url = f"http://127.0.0.1:{a.port}/generate"
            t = time.time()
            resp = sess.post(url, json=body, timeout=5400)
            resp.raise_for_status()
            d = resp.json()
            if a.arm == "a":
                text = d.get("content", "")
                output = list(map(int, d.get("tokens") or []))
                if not output and d.get("tokens_predicted", 0):
                    raise RuntimeError(
                        "llama-server did not return token ids; refusal to substitute tokenizer re-encoding"
                    )
                finish = {
                    "finish_reason": d.get("stop_type"),
                    "matched_stop": d.get("stopping_word"),
                    "tokens_predicted": d.get("tokens_predicted"),
                    "truncated": d.get("truncated"),
                }
            else:
                text = d.get("text", "")
                output = list(
                    map(
                        int,
                        d.get("output_ids", d.get("meta_info", {}).get("output_ids"))
                        or [],
                    )
                )
                m = d.get("meta_info", {})
                finish = {
                    "finish_reason": m.get("finish_reason"),
                    "stop_reason": m.get("stop_reason"),
                    "completion_tokens": m.get("completion_tokens"),
                    "reasoning_tokens": m.get("reasoning_tokens"),
                }
            match = strict_re.search(text)
            letter = match.group(1) if match else None
            row = {
                "arm": a.arm,
                "key": case["key"],
                "subject": case["subject"],
                "doc_id": case["doc_id"],
                "target": case["target"],
                "strict_pair": case["strict_pair"],
                "thinking": mode,
                "prompt_ids": ids,
                "prompt_tokens": len(ids),
                "original_prompt_tokens": original_prompt_len,
                "prompt_left_truncated_tokens": original_prompt_len - len(ids),
                "budget": budget,
                "request": body,
                "text": text,
                "output_ids": output,
                "generated_token_count": len(output),
                "finish": finish,
                "official_regex_letter": letter,
                "official_strict_match": letter == case["target"],
                "elapsed_s": round(time.time() - t, 3),
                "raw_response": d,
            }
            rows.append(row)
            print(
                a.arm,
                ci,
                case["key"],
                mode,
                budget,
                "tokens",
                len(output),
                "strict",
                row["official_strict_match"],
                "finish",
                finish,
                flush=True,
            )
pathlib.Path(a.out).write_text(
    json.dumps(
        {
            "arm": a.arm,
            "cases_file": a.cases,
            "modes": a.modes,
            "budgets": a.budgets,
            "stop_strings": ["Question:", "<eos>"],
            "ignore_eos": a.ignore_eos,
            "left_truncate_prompt": a.left_truncate_prompt,
            "official_regex": strict_re.pattern,
            "rows": rows,
        },
        indent=2,
        ensure_ascii=False,
    )
    + "\n"
)
print("wrote", a.out, "rows", len(rows))
