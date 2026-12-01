#!/home/ubuntu/venvs/sglang-3090/bin/python3
"""T020.3 — bounded Humming SM86 tuning sweep on the real b32 decode shapes.

Only the three mechanisms the task fixed are tested, using Humming's existing
TuningConfig interface (no new kernels, no full parameter search):

  1. use_stream_k = False when the output tile count already fills the GPU
     (removes the split-K reduction and its cross-CTA synchronisation).
  2. num_ctas_per_sm = 2 (with the heuristic and with 2/3 pipeline stages).
  3. evict_weights_first for grid_m == 1 -- NOT AVAILABLE in the installed
     humming 0.1.12 (g636ba8564): TuningConfig has no L2 eviction field and the
     launcher has no cache-hint plumbing, so this one is reported, not tested.

Every configuration is checked numerically against the heuristic one, because a
tuning override that changes the reduction order must not change the result.
"""

import json
import pathlib
import statistics
import sys

import torch

from humming import dtypes
from humming.config import GemmType
from humming.forward import humming_forward
from humming.schema import HummingInputSchema, HummingWeightSchema
from humming.transform import prepare_layer_config, transform_humming_tensors
from humming.tune import get_heuristics_config
from humming.config.enum import WeightScaleType
from humming.ops.weight import pack_weight

OUT = pathlib.Path(__file__).parent
GROUP = 32
M = 32

# (shape_n, shape_k, calls_per_decode_step) from the nsys trace of the real b32
# decode step, so the summary can be weighted by how much each shape costs.
SHAPES = [
    (30720, 3840, 48, "gate_up (all layers)"),
    (3840, 15360, 48, "down_proj (all layers)"),
    (8192, 3840, 40, "qkv SWA layers"),
    (3840, 4096, 40, "o_proj SWA layers"),
    (9216, 3840, 8, "qkv full layers"),
    (3840, 8192, 8, "o_proj full layers"),
]


def layer_config(n, k):
    schema = HummingWeightSchema(
        quant_method="humming",
        b_dtype=dtypes.uint4,
        bs_dtype=dtypes.bfloat16,
        weight_scale_group_size=GROUP,
        weight_scale_type=WeightScaleType.GROUP,
        has_zero_point=False,
    )
    return prepare_layer_config(
        shape_n=n,
        shape_k=k,
        weight_schema=schema,
        input_schema=None,
        pad_n_to_multiple=256,
        pad_k_to_multiple=128,
        torch_dtype=torch.bfloat16,
    )


def make_layer(n, k, seed=0):
    cfg = layer_config(n, k)
    gen = torch.Generator(device="cuda").manual_seed(seed)
    values = torch.randint(
        0, 16, (n, k), generator=gen, dtype=torch.int32, device="cuda"
    )
    packed = pack_weight(values, 4)
    scale = (
        torch.rand(n, k // GROUP, generator=gen, device="cuda", dtype=torch.float32)
        * 0.02
        + 0.005
    ).to(torch.bfloat16)
    tensors = transform_humming_tensors(
        cfg, {"weight": packed, "weight_scale": scale}, already_padded=False
    )
    locks = torch.zeros(1024, dtype=torch.int32, device="cuda")
    return cfg, tensors, locks


def run(cfg, t, x, tuning, locks):
    return humming_forward(
        cfg,
        inputs=x,
        weight=t["weight"],
        weight_scale=t.get("weight_scale"),
        compute_config={"use_f16_accum": False, "gemm_type": "dense"},
        tuning_config=json.dumps(tuning) if tuning else None,
        locks=locks,
    )


def timeit(cfg, t, x, tuning, locks, iters=16, reps=20):
    """Kernel time only: capture `iters` back-to-back calls in a CUDA graph.

    A plain launch loop measures Humming's Python dispatch (~100 us per call),
    which is larger than most of these kernels and hides the differences the
    sweep is looking for. Graph replay is also how the decode path runs.
    """
    for _ in range(3):
        y = run(cfg, t, x, tuning, locks)
    torch.cuda.synchronize()
    graph = torch.cuda.CUDAGraph()
    with torch.cuda.graph(graph):
        for _ in range(iters):
            y = run(cfg, t, x, tuning, locks)
    torch.cuda.synchronize()
    times = []
    for _ in range(5):
        s = torch.cuda.Event(True)
        e = torch.cuda.Event(True)
        s.record()
        for _ in range(reps):
            graph.replay()
        e.record()
        torch.cuda.synchronize()
        times.append(s.elapsed_time(e) / (iters * reps))
    return statistics.median(times), y


def variants(base):
    """The fixed candidate set, derived from the heuristic config."""
    v = {}
    v["baseline"] = None
    if base["use_stream_k"]:
        v["no_stream_k"] = {**base, "use_stream_k": False}
    v["cta2"] = {**base, "num_ctas_per_sm": 2}
    v["cta2_s2"] = {**base, "num_ctas_per_sm": 2, "num_stages": 2}
    v["cta2_s3"] = {**base, "num_ctas_per_sm": 2, "num_stages": 3}
    if base["use_stream_k"]:
        v["no_stream_k_cta2"] = {
            **base,
            "use_stream_k": False,
            "num_ctas_per_sm": 2,
        }
    return v


def main():
    results = {}
    total_base = 0.0
    total_best = 0.0
    for n, k, calls, label in SHAPES:
        cfg, t, locks = make_layer(n, k)
        x = torch.randn(M, k, device="cuda", dtype=torch.bfloat16) * 0.5
        base = get_heuristics_config(
            cfg, shape_m=M, use_f16_accum=False, gemm_type="dense"
        )
        ref_ms, ref = timeit(cfg, t, x, None, locks)
        print(
            f"\n=== N={n} K={k}  ({label}, {calls}/step)\n"
            f"    heuristic: block={base['block_shape']} warp={base['warp_shape']} "
            f"stream_k={base['use_stream_k']} ctas/sm={base['num_ctas_per_sm']} "
            f"stages={base['num_stages']} raster_gm={base.get('raster_group_m')} "
            f"-> {ref_ms * 1000:.1f} us",
            flush=True,
        )
        row = {"n": n, "k": k, "calls": calls, "label": label, "ms": {}}
        for name, cfg_over in variants(base).items():
            if cfg_over is None:
                ms, y = ref_ms, ref
            else:
                try:
                    ms, y = timeit(cfg, t, x, cfg_over, locks)
                except Exception as exc:  # noqa: BLE001 - report and continue
                    print(f"    {name:18s} FAILED: {type(exc).__name__}: {exc}")
                    row["ms"][name] = None
                    continue
            diff = (y.float() - ref.float()).abs().max().item()
            peak = max(ref.float().abs().max().item(), 1e-30)
            # bf16 has 8 explicit mantissa bits, so one ULP is 2**-8 of magnitude.
            ulp = diff / peak * 256
            rel = diff / peak
            flag = "" if ulp <= 2.0 else "  <-- NUMERICS CHANGED"
            print(
                f"    {name:18s} {ms * 1000:7.1f} us  {ref_ms / ms:5.3f}x  "
                f"maxdiff {diff:.4g} ({ulp:.1f} bf16 ULP){flag}",
                flush=True,
            )
            row["ms"][name] = {"us": ms * 1000, "rel_diff": rel}
        best = min(
            (v for v in row["ms"].values() if v),
            key=lambda v: v["us"],
        )
        total_base += ref_ms * calls
        total_best += best["us"] / 1000 * calls
        results[f"{n}x{k}"] = row
        del t, x, ref, cfg, locks
        torch.cuda.empty_cache()

    print(
        f"\nweighted per-step Humming GEMM time: baseline {total_base:.3f} ms, "
        f"best-per-shape {total_best:.3f} ms "
        f"({100 * (total_base - total_best) / total_base:+.1f} %)"
    )
    (OUT / "t0203_sweep.json").write_text(json.dumps(results, indent=1))
    print(f"json: {OUT / 't0203_sweep.json'}")


if __name__ == "__main__":
    assert torch.cuda.is_available() and torch.cuda.get_device_capability() == (8, 6)
    sys.exit(main())
