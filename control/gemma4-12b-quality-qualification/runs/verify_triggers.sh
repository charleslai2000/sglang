#!/usr/bin/env bash
# T021 — prove which kernels/graphs an arm actually ran.
#
#   T021_NSYS_SESSION=<launched-session> verify_triggers.sh <arm> <port> [seconds]
#
# Drives a 32-request batch within an existing Nsight session and reports which
# of the frozen-tree mechanisms appear: Humming W4A16 GEMM, the fused Q6_K head,
# FA2 ragged extend, and CUDA-graph replay. For arm B, Humming/fused-head/FA2
# must be absent; graph launches are shared server behavior, not C-exclusive.
set -Eeuo pipefail
ARM=${1:?arm}
PORT=${2:?port}
SECS=${3:-25}

DATA=/data/sglang-hicache/gemma4-12b/runs/t021/$ARM
NSYS=/usr/local/bin/nsys
OUT=$DATA/triggers
mkdir -p "$OUT"
export PROXY="" http_proxy="" https_proxy="" HTTP_PROXY="" HTTPS_PROXY=""

# The target service must be launched in this session with `nsys launch
# --session-new=...`; this script drives a finite batch, stops capture, and
# exports the trace. Starting collection here would miss a separately launched
# server process in this Nsight build.
SESSION=${T021_NSYS_SESSION:?launch the target service in T021_NSYS_SESSION first}
"$NSYS" start --session="$SESSION" -o "$OUT/trace" --force-overwrite=true \
  --sample=none --cpuctxsw=none > "$OUT/nsys-start.log" 2>&1
# Traffic: one 1K-token prompt per request, 32 of them, greedy.

/home/ubuntu/venvs/sglang-3090/bin/python - "$PORT" "$OUT/requests.jsonl" <<'PY'
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
import requests
port, out = sys.argv[1], sys.argv[2]
body = "The quick brown fox jumps over the lazy dog. " * 60
prompt = f"<start_of_turn>user\nSummarise the following text in one sentence:\n{body}<end_of_turn>\n<start_of_turn>model\n"
def go(i):
    t0 = time.time()
    r = requests.post(f"http://127.0.0.1:{port}/v1/completions",
                      json={"model": "m", "prompt": prompt, "max_tokens": 64,
                            "temperature": 0, "top_p": 1},
                      timeout=900)
    r.raise_for_status()
    d = r.json()
    return {"i": i, "wall": time.time() - t0,
            "prompt_tokens": d.get("usage", {}).get("prompt_tokens"),
            "text": d["choices"][0]["text"][:80]}
with ThreadPoolExecutor(max_workers=32) as pool:
    rows = list(pool.map(go, range(32)))
open(out, "w").write("\n".join(json.dumps(r) for r in rows))
print(f"32 requests done; prompt_tokens={rows[0]['prompt_tokens']} "
      f"median wall={sorted(r['wall'] for r in rows)[16]:.2f}s")
PY

"$NSYS" stop --session="$SESSION" > "$OUT/nsys-stop.log" 2>&1 || true
"$NSYS" export --type sqlite --force-overwrite=true -o "$OUT/trace.sqlite" "$OUT/trace.nsys-rep" >/dev/null 2>&1

/home/ubuntu/venvs/sglang-3090/bin/python - "$OUT/trace.sqlite" "$ARM" <<'PY'
import collections, sqlite3, sys
db, arm = sys.argv[1], sys.argv[2]
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
kern = collections.Counter()
for name, c in con.execute("""SELECT s.value, count(*) FROM CUPTI_ACTIVITY_KIND_KERNEL k
                              JOIN StringIds s ON k.demangledName = s.id GROUP BY s.value"""):
    kern[name] += c
api = collections.Counter()
try:
    for name, c in con.execute("""SELECT s.value, count(*) FROM CUPTI_ACTIVITY_KIND_RUNTIME r
                                  JOIN StringIds s ON r.nameId = s.id GROUP BY s.value"""):
        api[name] += c
except Exception:
    pass

def has(sub):
    return sum(c for n, c in kern.items() if sub in n)

humming = has("humming")
fused = has("main_kernel")
fa2_names = [(n, c) for n, c in kern.items() if "BatchPrefillWithRaggedKVCacheKernel" in n]
fa2 = sum(c for _, c in fa2_names)
attn = has("_fwd_kernel") + has("_fwd_grouped_kernel_stage1")
graphs = sum(c for n, c in api.items() if n.startswith("cudaGraphLaunch"))
print(f"arm={arm}")
print(f"  kernels_total={sum(kern.values())} distinct={len(kern)}")
print(f"  humming={humming} fused_q6k(main_kernel)={fused} FA2_ragged={fa2} triton_attn={attn}")
for name, count in fa2_names:
    print(f"    FA2: {name[:180]} x{count}")
print(f"  cudaGraphLaunch={graphs} (0 means every kernel ran eagerly)")
top = ", ".join(f"{n[:52]}x{c}" for n, c in kern.most_common(6))
print(f"  top: {top}")
verdict = {
    "a": "llama.cpp reference: no SGLang kernels expected",
    "b": "stock path" if humming == 0 and fused == 0 else "UNEXPECTED optimised kernels present",
    "c": "optimized path" if humming > 0 and fused > 0 and fa2 > 0 and graphs > 0 else "MISSING optimised mechanisms",
}[arm]
print(f"  verdict: {verdict}")
PY
