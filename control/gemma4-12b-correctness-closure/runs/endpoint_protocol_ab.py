#!/usr/bin/env python3
"""One explicit set, duplicated requests: native /generate vs lm_eval /v1/completions."""

import argparse, concurrent.futures, json, pathlib, re, time, requests

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, required=True)
p.add_argument("--cases", required=True)
p.add_argument("--out", required=True)
p.add_argument("--workers", type=int, default=1)
p.add_argument("--budget", type=int, default=4096)
a = p.parse_args()
cases = json.load(open(a.cases))["cases"]
sess = requests.Session()
rx = re.compile(r"answer is \(?([ABCDEFGHIJ])\)?")
rows = []


def send(item):
    i, c = item
    ids = c["prompt_ids_off"]
    common = {"temperature": 0, "stop": ["Question:", "<eos>"], "seed": 1234}
    body1 = {
        "input_ids": ids,
        "sampling_params": {**common, "top_p": 1, "max_new_tokens": a.budget},
        "return_token_ids": True,
        "return_logprob": False,
    }
    body2 = {"prompt": ids, "model": "gemma4", "max_tokens": a.budget, **common}
    out = {}
    for name, path, body in [
        ("native", "/generate", body1),
        ("completions", "/v1/completions", body2),
    ]:
        r = sess.post(f"http://127.0.0.1:{a.port}{path}", json=body, timeout=5400)
        r.raise_for_status()
        d = r.json()
        if name == "native":
            text = d.get("text", "")
            idsout = list(
                map(
                    int,
                    d.get("output_ids", d.get("meta_info", {}).get("output_ids")) or [],
                )
            )
            meta = d.get("meta_info", {})
            finish = {
                "finish_reason": meta.get("finish_reason"),
                "stop_reason": meta.get("stop_reason"),
                "completion_tokens": meta.get("completion_tokens"),
            }
        else:
            ch = d["choices"][0]
            text = ch.get("text", "")
            idsout = list(map(int, ch.get("tokens") or []))
            finish = {"finish_reason": ch.get("finish_reason"), "usage": d.get("usage")}
        m = rx.search(text)
        out[name] = {
            "text": text,
            "output_ids": idsout,
            "n_tokens": len(idsout),
            "letter": m.group(1) if m else None,
            "finish": finish,
            "request": body,
            "raw": d,
        }
    return {"key": c["key"], "target": c["target"], "prompt_ids": ids, **out}


with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as ex:
    for row in ex.map(send, enumerate(cases)):
        rows.append(row)
        print(
            row["key"],
            row["native"]["letter"],
            row["completions"]["letter"],
            row["native"]["n_tokens"],
            row["completions"]["n_tokens"],
            flush=True,
        )
pathlib.Path(a.out).write_text(
    json.dumps(
        {"n": len(rows), "workers": a.workers, "budget": a.budget, "rows": rows},
        indent=2,
    )
    + "\n"
)
print("wrote", a.out, len(rows))
