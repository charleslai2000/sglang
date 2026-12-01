"""Post-load conversion of GGUF Q4_0 tensors to Humming's W4A16 GEMM.

The GGUF loader keeps a Q4_0 tensor in llama.cpp's block layout: 32 weights share
one fp16 scale and occupy 16 bytes whose low nibbles are weights 0..15 and whose
high nibbles are weights 16..31; the value is ``(q - 8) * d``.

Humming stores an unsigned 4-bit weight with no zero point and applies the same
``q - 8`` rule, so the integer payload needs only a nibble de-interleave and a
re-pack -- the values are unchanged. The group scale has to live in the layer's
compute dtype (Humming's schemas and kernels take ``bs_dtype`` equal to the served
dtype here), so the fp16 checkpoint scale is widened to bf16, which is the only
numeric difference the conversion introduces; it is measured in the qualification
(`gguf_humming_audit`), never assumed.

Everything here runs once, after the GGUF loader has materialised the shards, and
keeps the native GGUF path intact: any layer that is not uniformly Q4_0, whose
shards disagree on K, or whose shapes Humming cannot take, simply stays on
``fused_mul_mat_gguf``.
"""

from __future__ import annotations

import json
import logging
import os
from typing import TYPE_CHECKING

import torch

if TYPE_CHECKING:
    from torch import nn

logger = logging.getLogger(__name__)

Q4_0_GROUP = 32
# Decode batch this model is served at (b32); the tuning override targets that bucket.
DECODE_M = 32
Q4_0_BLOCK_BYTES = 18
Q4_0_TYPE = 2  # gguf.GGMLQuantizationType.Q4_0

_CONVERT_TEMPLATE = "__gguf_humming_converted__"
_SKIP_TEMPLATE = "__gguf_humming_skipped__"

# Per-layer resident-memory accounting, written only when
# SGLANG_GGUF_HUMMING_MEM points at a JSONL path (T018). It records what the GGUF
# payload occupied before the conversion and what the Humming parameters occupy
# after it, plus the logical/padded geometry, so the extra resident bytes can be
# attributed layer by layer instead of guessed.
_MEM_STATS = {"layers": 0, "native": 0, "humming": 0}
_FINAL_STATS = {"modules": 0, "bytes": 0, "logged": False}


def _resident_bytes(module: nn.Module) -> dict[str, int]:
    out: dict[str, int] = {}
    for name, param in module._parameters.items():
        if torch.is_tensor(param):
            out[name] = param.numel() * param.element_size()
    for name, buf in module._buffers.items():
        if torch.is_tensor(buf):
            out[name] = buf.numel() * buf.element_size()
    return out


def _record_memory(
    layer: nn.Module,
    shape: tuple[int, int],
    shards: int,
    before: dict[str, int],
    after: dict[str, int],
) -> None:
    meta = getattr(layer, "humming_metas", {}).get("")
    record = {
        "layer": getattr(layer, "prefix", getattr(layer, "name", "?")),
        "shape_n": int(shape[0]),
        "shape_k": int(shape[1]),
        "shards": shards,
        "native_bytes": sum(before.values()),
        "humming_bytes": sum(after.values()),
        "native_parts": before,
        "humming_parts": after,
        "logical_n": getattr(meta, "shape_n", None) and meta.shape_n - meta.pad_shape_n,
        "logical_k": getattr(meta, "shape_k", None) and meta.shape_k - meta.pad_shape_k,
        "pad_shape_n": getattr(meta, "pad_shape_n", None),
        "pad_shape_k": getattr(meta, "pad_shape_k", None),
    }
    _MEM_STATS["layers"] += 1
    _MEM_STATS["native"] += record["native_bytes"]
    _MEM_STATS["humming"] += record["humming_bytes"]
    target = os.environ.get("SGLANG_GGUF_HUMMING_MEM")
    if target:
        with open(target, "a") as handle:
            handle.write(json.dumps(record) + "\n")
    if _MEM_STATS["layers"] % 48 == 0:
        try:
            alloc_gb = torch.cuda.memory_allocated() / (1 << 30)
            reserved_gb = torch.cuda.memory_reserved() / (1 << 30)
        except Exception:  # noqa: BLE001 - accounting must never break loading
            alloc_gb = reserved_gb = None
        logger.info(
            "GGUF->Humming memory: layers=%d native=%.3f GB humming=%.3f GB "
            "delta=%+.3f GB cuda_alloc=%.3f GB cuda_reserved=%.3f GB",
            _MEM_STATS["layers"],
            _MEM_STATS["native"] / (1 << 30),
            _MEM_STATS["humming"] / (1 << 30),
            (_MEM_STATS["humming"] - _MEM_STATS["native"]) / (1 << 30),
            alloc_gb if alloc_gb is not None else float("nan"),
            reserved_gb if reserved_gb is not None else float("nan"),
        )


def _ordered_shards(layer: nn.Module) -> list[str | None]:
    shard_id = getattr(layer.qweight, "shard_id", None)
    if not shard_id:
        return [None]
    return list(shard_id)


def q4_0_to_values_scales(
    qweight: torch.Tensor,
) -> tuple[torch.Tensor, torch.Tensor]:
    """llama.cpp Q4_0 blocks -> (unsigned 4-bit values, fp16 group scales).

    ``qweight`` is ``uint8 [rows, blocks * 18]``. Returns ``values`` (int32,
    ``[rows, blocks * 32]``, in the checkpoint's weight order) and ``scale``
    (fp16, ``[rows, blocks]``).
    """
    if qweight.dtype != torch.uint8:
        raise TypeError(f"Q4_0 payload must be uint8, got {qweight.dtype}")
    blocks = qweight.contiguous().view(qweight.shape[0], -1, Q4_0_BLOCK_BYTES)
    scale = blocks[:, :, :2].contiguous().view(torch.float16).view(blocks.shape[0], -1)
    quants = blocks[:, :, 2:]
    low = (quants & 0x0F).to(torch.int32)
    high = (quants >> 4).to(torch.int32)
    values = torch.cat((low, high), dim=-1).reshape(qweight.shape[0], -1)
    return values, scale



#: Rows converted per step. The whole-matrix path holds an int32 copy of the
#: values (4x the packed size), which is what makes the caching allocator reserve
#: ~1 GB of segments during load. Converting in row blocks bounds that transient
#: to a few MB; the packing is per-row, so the result is byte-identical.
_CONVERT_CHUNK_ROWS = int(os.environ.get("SGLANG_GGUF_HUMMING_CHUNK_ROWS", "512"))
_CHUNKED_CHECK_DONE = False


def _pack_chunked(qweight: torch.Tensor, rows: int, k: int, pack_weight):
    """llama.cpp Q4_0 blocks -> Humming payload, in bounded row blocks."""
    packed = torch.empty((rows, k // 8), dtype=torch.int32, device=qweight.device)
    scale = torch.empty((rows, k // Q4_0_GROUP), dtype=torch.float16, device=qweight.device)
    step = max(1, min(_CONVERT_CHUNK_ROWS, rows))
    for start in range(0, rows, step):
        stop = min(start + step, rows)
        block = qweight[start:stop].contiguous()
        block_bytes = block.view(block.shape[0], -1, Q4_0_BLOCK_BYTES)
        scales = block_bytes[:, :, :2].contiguous().view(torch.float16)
        quants = block_bytes[:, :, 2:]
        low = (quants & 0x0F).to(torch.int32)
        high = (quants >> 4).to(torch.int32)
        values = torch.cat((low, high), dim=-1).reshape(stop - start, -1)
        packed[start:stop] = pack_weight(values.contiguous(), 4)
        scale[start:stop] = scales.reshape(stop - start, -1)
        del block, block_bytes, quants, low, high, values
    return packed, scale


def _verify_chunked(qweight: torch.Tensor, packed: torch.Tensor, pack_weight) -> str:
    """One-time byte check: chunked packing == whole-matrix packing."""
    global _CHUNKED_CHECK_DONE
    if _CHUNKED_CHECK_DONE:
        return "skipped"
    whole_values, _ = q4_0_to_values_scales(qweight)
    whole = pack_weight(whole_values.contiguous(), 4)
    same = bool(torch.equal(whole, packed))
    del whole_values, whole
    _CHUNKED_CHECK_DONE = True
    logger.info(
        "GGUF->Humming chunked packing: %s (rows converted in blocks of %d)",
        "byte-identical to whole-matrix packing" if same else "MISMATCH",
        _CONVERT_CHUNK_ROWS,
    )
    return "identical" if same else "MISMATCH"


def _shard_spans(
    layer: nn.Module, ordered: list[str | None]
) -> list[tuple[int, int, int]]:
    """(row_start, row_end, k) per shard, in the padded GGUF matrix."""
    qweight = layer.qweight
    if ordered == [None]:
        rows, byte_cols = qweight.shape
        return [(0, rows, byte_cols // Q4_0_BLOCK_BYTES * Q4_0_GROUP)]
    spans = []
    for shard in ordered:
        start, end, byte_cols = qweight.shard_offset_map[shard]
        spans.append(
            (int(start), int(end), int(byte_cols) // Q4_0_BLOCK_BYTES * Q4_0_GROUP)
        )
    return spans


def _qweight_types(layer: nn.Module, ordered: list[str | None]) -> list[int]:
    qtype = layer.qweight_type
    if ordered == [None]:
        return [int(qtype.weight_type)]
    per_shard = getattr(qtype, "shard_weight_type", {}) or {}
    return [int(per_shard[shard]) for shard in ordered]


def record_module_memory(layer: nn.Module, converted: bool) -> None:
    """Log one layer's final resident bytes, whichever path it ended on.

    Called from ``GGUFLinearMethod.process_weights_after_loading`` so a
    ``SGLANG_GGUF_HUMMING=0`` run produces the same per-layer accounting as a
    converted run; the two JSONLs are then directly comparable by layer name.
    """
    target = os.environ.get("SGLANG_GGUF_HUMMING_MEM")
    if not target:
        return
    parts = _resident_bytes(layer)
    record = {
        "kind": "final",
        "layer": getattr(layer, "prefix", "?"),
        "converted": bool(converted),
        "bytes": sum(parts.values()),
        "parts": parts,
    }
    with open(target, "a") as handle:
        handle.write(json.dumps(record) + "\n")
    _FINAL_STATS["modules"] += 1
    _FINAL_STATS["bytes"] += record["bytes"]
    if os.environ.get("SGLANG_GGUF_HUMMING_RELEASE_CACHE", "0") not in ("", "0"):
        # The conversion transients (an int32 copy of the values, the packed
        # matrix, the padded copy) leave the caching allocator holding ~1 GB of
        # reserved segments. Release them after the last GGUF module, i.e. before
        # the KV pool is sized, so the transformed weights stay memory-neutral.
        if _FINAL_STATS["modules"] >= 190:
            torch.cuda.synchronize()
            torch.cuda.empty_cache()
    if not _FINAL_STATS["logged"] and _FINAL_STATS["modules"] >= 190:
        try:
            alloc_gb = torch.cuda.memory_allocated() / (1 << 30)
            reserved_gb = torch.cuda.memory_reserved() / (1 << 30)
            peak_gb = torch.cuda.max_memory_allocated() / (1 << 30)
            free_before = torch.cuda.mem_get_info()[0] / (1 << 30)
            torch.cuda.empty_cache()
            free_after = torch.cuda.mem_get_info()[0] / (1 << 30)
        except Exception:  # noqa: BLE001
            alloc_gb = reserved_gb = peak_gb = float("nan")
            free_before = free_after = float("nan")
        logger.info(
            "GGUF final modules=%d params=%.3f GB cuda_alloc=%.3f GB "
            "cuda_reserved=%.3f GB cuda_peak=%.3f GB free_before_ec=%.3f GB "
            "free_after_ec=%.3f GB",
            _FINAL_STATS["modules"],
            _FINAL_STATS["bytes"] / (1 << 30),
            alloc_gb,
            reserved_gb,
            peak_gb,
            free_before,
            free_after,
        )
        _FINAL_STATS["logged"] = True
        if os.environ.get("SGLANG_GGUF_HUMMING_MEM_SNAPSHOT", "0") not in ("", "0"):
            try:
                agg: dict[int, int] = {}
                for segment in torch.cuda.memory_snapshot():
                    for block in segment.get("blocks", ()):
                        if block.get("state") != "active_allocated":
                            continue
                        size = int(block.get("size", 0))
                        if size:
                            agg[size] = agg.get(size, 0) + 1
                top = sorted(agg.items(), key=lambda kv: -(kv[0] * kv[1]))[:6]
                logger.info(
                    "GGUF mem snapshot: active_alloc=%.3f GB top=%s",
                    sum(size * count for size, count in agg.items()) / (1 << 30),
                    ", ".join(f"{size}B x{count}" for size, count in top),
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("GGUF mem snapshot failed: %s", exc)


def maybe_convert_layer(layer: nn.Module, params_dtype: torch.dtype) -> bool:
    """Convert one loaded GGUF linear layer to Humming. Returns True on success.

    Never raises for an unsupported layer: it records the reason and leaves the
    layer on the native GGUF path, because a partially converted fused tensor
    would be wrong rather than slow.
    """
    from sglang.srt.environ import envs

    if os.environ.get("SGLANG_GGUF_EXACT_LINEAR", "0") not in ("", "0"):
        # The FP32 oracle reads the GGUF payload; keep it on the native path.
        return False
    if not envs.SGLANG_GGUF_HUMMING.get():
        return False
    if getattr(layer, "is_humming_converted", False):
        return True
    qweight = getattr(layer, "qweight", None)
    if not torch.is_tensor(qweight) or qweight.dim() != 2:
        return False
    if getattr(layer, "bias", None) is not None and not torch.is_tensor(layer.bias):
        return False

    ordered = _ordered_shards(layer)
    types = _qweight_types(layer, ordered)
    if any(t != Q4_0_TYPE for t in types):
        _skip(layer, f"mixed_or_non_q4_0 types={types}")
        return False
    spans = _shard_spans(layer, ordered)
    ks = {k for _s, _e, k in spans}
    if len(ks) != 1:
        _skip(layer, f"shards disagree on K: {sorted(ks)}")
        return False
    k = ks.pop()
    rows = int(qweight.shape[0])
    if k % Q4_0_GROUP or k == 0:
        _skip(layer, f"K={k} is not a multiple of {Q4_0_GROUP}")
        return False

    from sglang.srt.layers.quantization import humming as humming_method

    humming_method._lazy_import_humming()
    HummingMethod = humming_method.HummingMethod
    from humming import dtypes, ops
    from humming.config.enum import WeightScaleType
    from humming.schema.humming import HummingWeightSchema

    audit_path = os.environ.get("SGLANG_GGUF_HUMMING_AUDIT")
    probe = None
    native_ref = None
    if audit_path:
        torch.manual_seed(20261129)
        probe = torch.randn(4, k, device=qweight.device, dtype=params_dtype) * 0.5
        native_ref = _native_forward(layer, probe)

    if _CONVERT_CHUNK_ROWS > 0:
        packed, scale = _pack_chunked(qweight, rows, k, ops.pack_weight)
        check = _verify_chunked(qweight, packed, ops.pack_weight)
        if check != "identical" and check != "skipped":
            raise RuntimeError(
                f"chunked Q4_0 packing differs from whole-matrix packing ({check})"
            )
    else:
        values, scale = q4_0_to_values_scales(qweight)
        if values.shape != (rows, k):
            _skip(layer, f"decoded shape {tuple(values.shape)} != {(rows, k)}")
            return False
        packed = ops.pack_weight(values.contiguous(), 4)
        del values
    scale_compute = scale.to(params_dtype)
    scale_rel = (scale_compute.float() - scale.float()).abs().max().item() / max(
        scale.float().abs().max().item(), 1e-30
    )

    native_before = _resident_bytes(layer)
    bias = getattr(layer, "bias", None)
    has_bias = torch.is_tensor(bias)
    # Drop the GGUF payload before the Humming parameters exist so the packed
    # matrix is never resident twice.
    for name in ("qweight", "qweight_type"):
        if name in layer._parameters:
            del layer._parameters[name]
    if hasattr(layer, "_buffers"):
        layer._buffers.pop("qweight", None)
        layer._buffers.pop("qweight_type", None)

    layer.weight = torch.nn.Parameter(packed, requires_grad=False)
    layer.weight_scale = torch.nn.Parameter(scale_compute, requires_grad=False)

    schema = HummingWeightSchema(
        quant_method="humming",
        b_dtype=dtypes.uint4,
        bs_dtype=dtypes.DataType.from_torch_dtype(params_dtype),
        weight_scale_group_size=Q4_0_GROUP,
        weight_scale_type=WeightScaleType.GROUP,
        has_zero_point=False,
    )
    HummingMethod.prepare_layer_meta(
        layer=layer,
        shape_n=rows,
        shape_k=k,
        weight_schema=schema,
        input_schema=None,
        pad_n_to_multiple=256,
        pad_k_to_multiple=128,
        has_bias=has_bias,
        torch_dtype=params_dtype,
    )
    HummingMethod.transform_humming_layer(layer)
    layer.humming_compute_config = '{"use_f16_accum": %s, "gemm_type": "dense"}' % (
        "true" if envs.SGLANG_HUMMING_USE_F16_ACCUM.get() else "false"
    )
    layer.humming_tuning_config = _decode_tuning_config(layer)
    if getattr(layer, "locks", None) is None:
        layer.register_buffer(
            "locks", torch.zeros(1024, dtype=torch.int32, device=packed.device)
        )
    layer.is_humming_converted = True
    layer.gguf_humming_meta = {
        "shape_n": rows,
        "shape_k": k,
        "shards": len(ordered),
        "scale_dtype": str(scale_compute.dtype),
        "scale_max_rel_deviation": scale_rel,
    }
    setattr(
        layer,
        _CONVERT_TEMPLATE,
        " ".join(f"{key}={value}" for key, value in layer.gguf_humming_meta.items()),
    )
    _record_memory(layer, (rows, k), len(ordered), native_before, _resident_bytes(layer))
    if audit_path:
        _audit(layer, k, native_ref, apply_humming(layer, probe, None))
    if os.environ.get("SGLANG_GGUF_HUMMING_VERBOSE"):
        logger.info(
            "GGUF->Humming: n=%d k=%d shards=%d scale=%s max_rel_dev=%.3e",
            rows,
            k,
            len(ordered),
            scale_compute.dtype,
            scale_rel,
        )
    return True


def _native_forward(layer: nn.Module, x: torch.Tensor) -> torch.Tensor:
    """The unchanged GGUF path, used only by the conversion audit."""
    from sglang.srt.layers.quantization.gguf import (
        _ordered_gguf_shard_ids,
        fused_mul_mat_gguf,
    )

    shard_id = getattr(layer.qweight, "shard_id", None)
    if not shard_id:
        return fused_mul_mat_gguf(
            x, layer.qweight, int(layer.qweight_type.weight_type)
        )
    outs = []
    for shard in _ordered_gguf_shard_ids(shard_id):
        start, end, cols = layer.qweight.shard_offset_map[shard]
        outs.append(
            fused_mul_mat_gguf(
                x,
                layer.qweight[start:end, :cols].contiguous(),
                int(layer.qweight_type.shard_weight_type[shard]),
            )
        )
    return torch.cat(outs, dim=1)


def _audit(layer: nn.Module, k: int, reference: torch.Tensor, got: torch.Tensor) -> None:
    import json

    path = os.environ.get("SGLANG_GGUF_HUMMING_AUDIT")
    if not path:
        return
    ref = reference.float()
    rel = (got.float() - ref).abs().max().item() / max(ref.abs().max().item(), 1e-30)
    record = {
        "layer": getattr(layer, "prefix", None) or type(layer).__name__,
        **getattr(layer, "gguf_humming_meta", {}),
        "probe_k": k,
        "gemm_max_rel_diff_vs_native": rel,
    }
    with open(path, "a") as handle:
        handle.write(json.dumps(record) + "\n")


def _skip(layer: nn.Module, reason: str) -> None:
    setattr(layer, _SKIP_TEMPLATE, reason)
    logger.info("GGUF->Humming skipped (%s): keeps the native GGUF GEMM", reason)


def _decode_tuning_config(layer: nn.Module) -> str | None:
    """Optional b32 decode override for Humming's own tuning heuristic (T020.3).

    Humming derives tile shape, stream-K and CTAs/SM per (shape, M) from its
    heuristics. At the decode M of this model every layer lands on 1 CTA/SM,
    which under-fills the SMs on a 120-tile GEMM, so the bucket that contains
    M=32 is rebuilt with num_ctas_per_sm=2 and every other bucket is left
    exactly as the heuristic chose. Returned as a JSON string so the kernel
    cache key stays a cheap hash rather than a re-serialisation per call.
    """
    from sglang.srt.environ import envs

    if envs.SGLANG_HUMMING_DECODE_TUNING.get() != "cta2":
        return None
    from humming.tune import get_heuristics_config

    from sglang.srt.layers.quantization import humming as humming_method

    humming_method._lazy_import_humming()
    meta = humming_method.HummingMethod._get_meta(layer)
    configs = get_heuristics_config(
        layer_config=meta,
        use_f16_accum=envs.SGLANG_HUMMING_USE_F16_ACCUM.get(),
        gemm_type="dense",
    )
    patched = []
    for lo, hi, config in configs:
        # The launcher selects a bucket with `lo < shape_m <= hi`, so use the
        # same half-open rule here and patch exactly one bucket.
        if lo < DECODE_M <= hi and _fits_two_ctas(meta, config):
            config = {**config, "num_ctas_per_sm": 2}
        patched.append([lo, hi, config])
    return json.dumps(patched)


def _fits_two_ctas(meta, config) -> bool:
    """Apply Humming's own shared-memory ceiling before doubling the CTAs."""
    try:
        from humming.config import GemmType
        from humming.tune import get_heuristics_class
        from humming.utils.smem import estimate_smem_size_layer

        smem = estimate_smem_size_layer(
            meta,
            tuple(config["block_shape"]),
            GemmType.DENSE,
            config["num_stages"],
        )
        return 2 * smem <= get_heuristics_class().max_smem_size
    except Exception:  # noqa: BLE001 - leave the heuristic untouched
        return False


def apply_humming(
    layer: nn.Module, x: torch.Tensor, bias: torch.Tensor | None
) -> torch.Tensor:
    from sglang.srt.layers.quantization import humming as humming_method

    humming_method._lazy_import_humming()
    output = humming_method.HummingMethod.forward_layer(
        layer=layer,
        inputs=x.reshape(-1, x.size(-1)),
        compute_config=layer.humming_compute_config,
        tuning_config=getattr(layer, "humming_tuning_config", None),
    )
    out = output.view(*x.shape[:-1], output.size(-1))
    if bias is not None:
        out = out + bias
    return out
