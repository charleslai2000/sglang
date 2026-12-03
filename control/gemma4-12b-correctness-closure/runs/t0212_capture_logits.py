#!/usr/bin/env python3
"""Capture next-token logits and local rank/margin on fixed identical histories."""

import argparse, json, time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--arm", choices=["a", "c"], required=True)
p.add_argument("--port", type=int, required=True)
p.add_argument("--out", required=True)
p.add_argument(
    "--inputs", default="/data/sglang-hicache/gemma4-12b/runs/t0211/fixed-inputs.json"
)
p.add_argument("--generations", required=True)
p.add_argument("--indices", required=True)
p.add_argument("--prefix-lengths", required=True)
p.add_argument("--sglang-dump-dir")
p.add_argument("--sglang-layer-dump-dir")
p.add_argument("--llama-logits-api", action="store_true")
p.add_argument("--prepare-histories-dir")
a = p.parse_args()
fixture = json.load(open(a.inputs))
gens = json.load(open(a.generations))
selected = [int(i) for i in a.indices.split(",")]
positions = [int(i) for i in a.prefix_lengths.split(",")]
assert len(selected) == len(positions)
gen_by_key = {(x["subject"], x["doc_id"]): x for x in gens["cases"]}
if a.prepare_histories_dir:
    target = Path(a.prepare_histories_dir)
    target.mkdir(parents=True, exist_ok=True)
    for idx, pos in zip(selected, positions):
        x = fixture["items"][idx]
        g = gen_by_key[(x["subject"], x["doc_id"])]
        history = x["token_ids"] + g["output_ids"][:pos]
        if len(history) != len(x["token_ids"]) + pos:
            raise ValueError(f"incomplete history index {idx}")
        (target / f"history-{idx}.json").write_text(
            json.dumps(
                {
                    "subject": x["subject"],
                    "doc_id": x["doc_id"],
                    "question_id": x["question_id"],
                    "prompt_sha256": x["prompt_sha256"],
                    "prefix_len": pos,
                    "token_ids": history,
                }
            )
            + "\n"
        )
    raise SystemExit(0)
import numpy as np, requests

s = requests.Session()
rows = []
for idx, pos in zip(selected, positions):
    x = fixture["items"][idx]
    key = (x["subject"], x["doc_id"])
    g = gen_by_key[key]
    history = x["token_ids"] + g["output_ids"][:pos]
    if len(history) != len(x["token_ids"]) + pos:
        raise ValueError(f"incomplete history {key}")
    dump_dir = Path(a.sglang_dump_dir) if a.arm == "c" and a.sglang_dump_dir else None
    before = set(dump_dir.glob("logits-*.npy")) if dump_dir else set()
    layer_dir = Path(a.sglang_layer_dump_dir) if a.arm == "c" and a.sglang_layer_dump_dir else None
    layer_before = set(layer_dir.glob("layers-*.npz")) if layer_dir else set()
    if a.arm == "a":
        if not a.llama_logits_api:
            raise RuntimeError("llama.cpp full-logit capture extension required")
        body = {
            "prompt": history,
            "n_predict": 0,
            "temperature": 0,
            "top_k": 1,
            "return_tokens": False,
            "cache_prompt": False,
            "id_slot": 0,
            "t0212_return_full_logits": True,
        }
        r = s.post(f"http://127.0.0.1:{a.port}/completion", json=body, timeout=1800)
        r.raise_for_status()
        logits = np.asarray(r.json()["t0212_logits"], dtype=np.float32)
    else:
        if not a.sglang_dump_dir:
            raise RuntimeError("SGLang dump dir required")
        body = {
            "input_ids": history,
            "sampling_params": {"temperature": 0, "top_p": 1, "max_new_tokens": 1},
            "return_logprob": False,
            "return_token_ids": True,
        }
        r = s.post(f"http://127.0.0.1:{a.port}/generate", json=body, timeout=1800)
        r.raise_for_status()
        d = r.json()
        after = sorted(set(dump_dir.glob("logits-*.npy")) - before)
        for _ in range(50):
            if after:
                break
            time.sleep(0.1)
            after = sorted(set(dump_dir.glob("logits-*.npy")) - before)
        if len(after) != 1:
            raise RuntimeError(f"expected one logits dump, got {after}")
        if d.get("output_ids") != [int(np.load(after[0]).argmax())]:
            raise RuntimeError(f"captured raw argmax disagrees with generated token: {d.get('output_ids')}")
        logits = np.load(after[0]).reshape(-1).astype(np.float32)
        if a.sglang_layer_dump_dir:
            layer_files = sorted(set(layer_dir.glob("layers-*.npz")) - layer_before)
            for _ in range(50):
                if layer_files:
                    break
                time.sleep(0.1)
                layer_files = sorted(set(layer_dir.glob("layers-*.npz")) - layer_before)
            if len(layer_files) != 1:
                raise RuntimeError(f"expected one layer archive for this request, got {layer_files}")
            with np.load(layer_files[0]) as archive:
                if set(archive.files) != {f"layer_{i:02d}" for i in range(48)}:
                    raise RuntimeError(f"expected all 48 layer outputs, got {archive.files}")
                for layer_name in archive.files:
                    np.save(Path(a.out).with_suffix(f".{idx}.{layer_name}.npy"), archive[layer_name])
    if logits.shape != (262144,):
        raise RuntimeError(f"expected vocab 262144, got {logits.shape}")
    order = np.argpartition(logits, -10)[-10:]
    order = order[np.argsort(logits[order])[::-1]]
    rows.append(
        {
            "index": idx,
            "subject": x["subject"],
            "doc_id": x["doc_id"],
            "question_id": x["question_id"],
            "prompt_sha256": x["prompt_sha256"],
            "history_token_count": len(history),
            "prefix_len": pos,
            "argmax_id": int(order[0]),
            "argmax_logit": float(logits[order[0]]),
            "runnerup_id": int(order[1]),
            "runnerup_logit": float(logits[order[1]]),
            "margin": float(logits[order[0]] - logits[order[1]]),
            "top10": [[int(i), float(logits[i])] for i in order],
        }
    )
    np.save(Path(a.out).with_suffix(f".{idx}.npy"), logits)
    print(
        a.arm,
        key,
        "prefix",
        pos,
        "argmax",
        int(order[0]),
        "margin",
        float(logits[order[0]] - logits[order[1]]),
        flush=True,
    )
Path(a.out).write_text(json.dumps({"arm": a.arm, "cases": rows}, indent=2) + "\n")
