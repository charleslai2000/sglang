#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T020.3 — check the exact tuning config the layers will pass, on real shapes.

`_decode_tuning_config()` returns Humming's own heuristic list with the bucket
that contains M=32 rebuilt as num_ctas_per_sm=2. This script reproduces that
string verbatim (same call, same patch), feeds it through the public
`humming_forward` entry point as a JSON string, and compares against the
untouched heuristic on the six GEMM shapes of the b32 decode step.
"""

import json
import pathlib
import statistics

import torch

from humming import dtypes
from humming.config.enum import WeightScaleType
from humming.forward import humming_forward
from humming.ops.weight import pack_weight
from humming.schema import HummingWeightSchema
from humming.transform import prepare_layer_config, transform_humming_tensors
from humming.tune import get_heuristics_config

OUT = pathlib.Path(__file__).parent
GROUP = 32
M = 32
SHAPES = [
    (30720, 3840),
    (3840, 15360),
    (8192, 3840),
    (3840, 4096),
    (9216, 3840),
    (3840, 8192),
]


def make(n, k):
    schema = HummingWeightSchema(
        quant_method="humming",
        b_dtype=dtypes.uint4,
        bs_dtype=dtypes.bfloat16,
        weight_scale_group_size=GROUP,
        weight_scale_type=WeightScaleType.GROUP,
        has_zero_point=False,
    )
    cfg = prepare_layer_config(
        shape_n=n,
        shape_k=k,
        weight_schema=schema,
        input_schema=None,
        pad_n_to_multiple=256,
        pad_k_to_multiple=128,
        torch_dtype=torch.bfloat16,
    )
    gen = torch.Generator(device="cuda").manual_seed(0)
    values = torch.randint(
        0, 16, (n, k), generator=gen, dtype=torch.int32, device="cuda"
    )
    scale = (
        torch.rand(n, k // GROUP, generator=gen, device="cuda", dtype=torch.float32)
        * 0.02
        + 0.005
    ).to(torch.bfloat16)
    t = transform_humming_tensors(
        cfg,
        {"weight": pack_weight(values, 4), "weight_scale": scale},
        already_padded=False,
    )
    locks = torch.zeros(1024, dtype=torch.int32, device="cuda")
    return cfg, t, locks


def patched_list(cfg):
    """Exactly what gguf_humming._decode_tuning_config builds for SGLANG_HUMMING_DECODE_TUNING=cta2."""
    patched = []
    touched = []
    for lo, hi, config in get_heuristics_config(
        cfg, use_f16_accum=False, gemm_type="dense"
    ):
        if lo < 32 <= hi:
            config = {**config, "num_ctas_per_sm": 2}
            touched.append((lo, hi, config["block_shape"], config["num_stages"]))
        patched.append([lo, hi, config])
    return json.dumps(patched), touched


def timed(cfg, t, x, tuning, locks, iters=16, reps=20):
    for _ in range(3):
        humming_forward(
            cfg,
            inputs=x,
            weight=t["weight"],
            weight_scale=t["weight_scale"],
            compute_config={"use_f16_accum": False, "gemm_type": "dense"},
            tuning_config=tuning,
            locks=locks,
        )
    torch.cuda.synchronize()
    g = torch.cuda.CUDAGraph()
    with torch.cuda.graph(g):
        for _ in range(iters):
            y = humming_forward(
                cfg,
                inputs=x,
                weight=t["weight"],
                weight_scale=t["weight_scale"],
                compute_config={"use_f16_accum": False, "gemm_type": "dense"},
                tuning_config=tuning,
                locks=locks,
            )
    torch.cuda.synchronize()
    ts = []
    for _ in range(5):
        s, e = torch.cuda.Event(True), torch.cuda.Event(True)
        s.record()
        for _ in range(reps):
            g.replay()
        e.record()
        torch.cuda.synchronize()
        ts.append(s.elapsed_time(e) / (iters * reps))
    return statistics.median(ts), y


def main():
    rows = []
    for n, k in SHAPES:
        cfg, t, locks = make(n, k)
        x = torch.randn(M, k, device="cuda", dtype=torch.bfloat16) * 0.5
        tuning, touched = patched_list(cfg)
        base_ms, ref = timed(cfg, t, x, None, locks)
        new_ms, y = timed(cfg, t, x, tuning, locks)
        diff = (y.float() - ref.float()).abs().max().item()
        ulp = diff / max(ref.float().abs().max().item(), 1e-30) * 256
        print(
            f"N={n:>6} K={k:>6}  base {base_ms * 1000:6.1f} us -> {new_ms * 1000:6.1f} us  "
            f"{base_ms / new_ms:5.3f}x  maxdiff {diff:.4g} ({ulp:.1f} bf16 ULP)  "
            f"buckets_patched={len(touched)} target={touched[0][0]}<M<={touched[0][1]}",
            flush=True,
        )
        rows.append(
            {"n": n, "k": k, "base_us": base_ms * 1000, "new_us": new_ms * 1000}
        )
        del t, x, ref, cfg, locks
        torch.cuda.empty_cache()
    speed = sum(r["base_us"] for r in rows) / sum(r["new_us"] for r in rows)
    print(f"\nunweighted mean speedup over the six shapes: {speed:.3f}x")
    (OUT / "t0203_integration.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    assert torch.cuda.is_available() and torch.cuda.get_device_capability() == (8, 6)
    main()
