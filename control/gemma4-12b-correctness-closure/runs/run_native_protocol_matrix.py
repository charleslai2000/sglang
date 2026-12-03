#!/usr/bin/env python3
"""Run paired native A/C generation budgets and thinking prompt variants."""

import argparse, json, pathlib, requests, time

ap = argparse.ArgumentParser()
ap.add_argument("--arm", choices=["a", "c"], required=True)
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--cases", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--budgets", default="1024,4096")
ap.add_argument("--modes", default="off,on")
a = ap.parse_args()
cases = json.load(open(a.cases))["cases"]
sess = requests.Session()
rows = []
for ci, case in enumerate(cases):
    for mode in a.modes.split(","):
        ids = case[f"prompt_ids_{mode}"]
        for budget in map(int, a.budgets.split(",")):
            if a.arm == "a":
                body = {
                    "prompt": ids,
                    "n_predict": budget,
                    "temperature": 0,
                    "top_k": 1,
                    "n_probs": 1,
                    "return_tokens": True,
                    "cache_prompt": False,
                    "id_slot": 0,
                    "stop": ["Question:", "<turn|>"],
                }
                url = f"http://127.0.0.1:{a.port}/completion"
            else:
                body = {
                    "input_ids": ids,
                    "sampling_params": {
                        "temperature": 0,
                        "top_p": 1,
                        "max_new_tokens": budget,
                        "stop": ["Question:"],
                        "stop_token_ids": [1, 50, 106],
                    },
                    "return_token_ids": True,
                    "return_logprob": False,
                }
                url = f"http://127.0.0.1:{a.port}/generate"
            t = time.time()
            r = sess.post(url, json=body, timeout=5400)
            r.raise_for_status()
            d = r.json()
            if a.arm == "a":
                output = d.get("tokens") or []
                meta = {
                    "finish_reason": d.get("stop_type"),
                    "stopping_word": d.get("stopping_word"),
                    "tokens_predicted": d.get("tokens_predicted"),
                    "timings": d.get("timings"),
                }
                text = d.get("content", "")
                raw = d
            else:
                output = (
                    d.get("output_ids", d.get("meta_info", {}).get("output_ids")) or []
                )
                m = d.get("meta_info", {})
                meta = {
                    "finish_reason": m.get("finish_reason"),
                    "stop_reason": m.get("stop_reason"),
                    "completion_tokens": m.get("completion_tokens"),
                    "prompt_tokens": m.get("prompt_tokens"),
                }
                text = d.get("text", "")
                raw = d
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
                "budget": budget,
                "output_ids": output,
                "generated_token_count": len(output),
                "finish": meta,
                "text": text,
                "elapsed_s": round(time.time() - t, 3),
                "thinking_control_ids": {
                    "think": 98,
                    "channel": 100,
                    "channel_end": 101,
                    "turn": 105,
                    "turn_end": 106,
                },
                "contains_think_token": 98 in [int(x) for x in output],
                "contains_channel_token": 100 in [int(x) for x in output],
            }
            # preserve raw server metadata, including SGLang reason if present
            row["raw"] = raw
            rows.append(row)
            print(
                a.arm,
                case["key"],
                mode,
                budget,
                "generated",
                len(output),
                "finish",
                meta,
                flush=True,
            )
pathlib.Path(a.out).write_text(
    json.dumps(
        {
            "arm": a.arm,
            "cases_file": a.cases,
            "budgets": a.budgets,
            "modes": a.modes,
            "stop_strings": ["Question:"],
            "stop_token_ids": [1, 50, 106],
            "rows": rows,
        },
        indent=2,
    )
    + "\n"
)
print("wrote", a.out, "rows", len(rows))
