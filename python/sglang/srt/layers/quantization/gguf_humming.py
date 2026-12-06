"""Convert supported GGUF Q4_0 linear weights to Humming W4A16."""

from __future__ import annotations

import json
import logging
import os
from typing import TYPE_CHECKING

import torch

if TYPE_CHECKING:
    from torch import nn

logger = logging.getLogger(__name__)
Q4_0_TYPE = 2
GROUP_SIZE = 32
BLOCK_BYTES = 18
_RECORDED_STORAGE_PTRS: set[tuple[str, int]] = set()


def _ordered_shards(layer: nn.Module) -> list[str | None]:
    shard_ids = getattr(layer.qweight, "shard_id", None)
    if not shard_ids:
        return [None]
    if len(shard_ids) == 3 and set(shard_ids) == {"q", "k", "v"}:
        return ["q", "k", "v"]
    if all(isinstance(item, int) for item in shard_ids):
        return sorted(shard_ids)
    return list(shard_ids)


def _convert_chunk_rows() -> int:
    from sglang.srt.environ import envs

    return max(1, int(envs.SGLANG_GGUF_HUMMING_CHUNK_ROWS.get()))


def _decode(qweight: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    if qweight.dtype != torch.uint8 or qweight.ndim != 2:
        raise TypeError("Q4_0 payload must be a rank-2 uint8 tensor")
    if qweight.shape[1] % BLOCK_BYTES:
        raise ValueError("Q4_0 row width is not a whole number of blocks")
    blocks = qweight.contiguous().view(qweight.shape[0], -1, BLOCK_BYTES)
    scales = blocks[:, :, :2].contiguous().view(torch.float16)
    quants = blocks[:, :, 2:]
    values = torch.cat(
        ((quants & 0x0F).to(torch.int32), (quants >> 4).to(torch.int32)), dim=-1
    ).reshape(qweight.shape[0], -1)
    return values, scales.reshape(qweight.shape[0], -1)


def _pack_weight_humming(values: torch.Tensor) -> torch.Tensor:
    from humming import ops

    # GGML Q4_0 stores unsigned nibbles in [0, 15] with the implicit zero
    # point 8. Humming's uint4 linear schema also uses (q - 8), but its packed
    # int32 representation encodes signed two's-complement nibbles; xor 0x88
    # per byte matches Humming's built-in W4A16 checkpoint conversion.
    signed_nibbles = values - 8
    return ops.pack_weight(signed_nibbles.contiguous(), 4)


def maybe_convert_layer(layer: nn.Module, params_dtype: torch.dtype) -> bool:
    from sglang.srt.environ import envs

    if not envs.SGLANG_GGUF_HUMMING.get():
        return False
    # The GGUF vocabulary embedding owns the tied LM-head table. Keep its
    # non-Q4_K payload packed for lookup and logits; convert Q4_0 projections only.
    from sglang.srt.layers.vocab_parallel_embedding import VocabParallelEmbedding

    if isinstance(layer, VocabParallelEmbedding):
        return False
    if getattr(layer, "is_humming_converted", False):
        return True
    qweight = getattr(layer, "qweight", None)
    if not torch.is_tensor(qweight) or qweight.ndim != 2:
        return False
    shards = _ordered_shards(layer)
    qtype = layer.qweight_type
    types = (
        [int(qtype.weight_type)]
        if shards == [None]
        else [int(qtype.shard_weight_type[s]) for s in shards]
    )
    if not types or any(value != Q4_0_TYPE for value in types):
        return False
    if shards == [None]:
        spans = [(0, qweight.shape[0], qweight.shape[1])]
    else:
        spans = [tuple(layer.qweight.shard_offset_map[s]) for s in shards]
    if len({int(cols) for _, _, cols in spans}) != 1:
        return False
    n = int(qweight.shape[0])
    logical_k = int(spans[0][2]) // BLOCK_BYTES * GROUP_SIZE
    if logical_k == 0 or int(spans[0][2]) % BLOCK_BYTES:
        return False

    from sglang.srt.layers.quantization import humming as humming_method

    humming_method._lazy_import_humming()
    from humming import dtypes
    from humming.config.enum import WeightScaleType
    from humming.schema.humming import HummingWeightSchema

    packed = torch.empty((n, logical_k // 8), dtype=torch.int32, device=qweight.device)
    scales = torch.empty(
        (n, logical_k // GROUP_SIZE), dtype=torch.float16, device=qweight.device
    )
    chunk_rows = _convert_chunk_rows()
    try:
        for row_start, row_end, byte_cols in spans:
            # Convert bounded row tiles independently; temporary decoded int32
            # values are released before moving to the next tile.
            for start in range(row_start, row_end, chunk_rows):
                stop = min(start + chunk_rows, row_end)
                tile = qweight[start:stop, : int(byte_cols)]
                values, block_scales = _decode(tile)
                packed[start:stop, : logical_k // 8] = _pack_weight_humming(values)
                scales[start:stop] = block_scales
                del tile, values, block_scales
    except Exception:
        del packed, scales
        raise
    scales = scales.to(params_dtype)
    if packed.shape != (n, logical_k // 8) or scales.shape != (
        n,
        logical_k // GROUP_SIZE,
    ):
        raise ValueError("Converted Q4_0 payload has unexpected Humming geometry")

    # Fused shards with different logical K cannot share one packed dense matrix.
    if shards != [None] and len({int(cols) for _, _, cols in spans}) != 1:
        del packed, scales
        return False
    del layer._parameters["qweight"]
    del layer._parameters["qweight_type"]
    layer.weight = torch.nn.Parameter(packed, requires_grad=False)
    layer.weight_scale = torch.nn.Parameter(scales, requires_grad=False)
    schema = HummingWeightSchema(
        quant_method="humming",
        b_dtype=dtypes.uint4,
        bs_dtype=dtypes.DataType.from_torch_dtype(params_dtype),
        weight_scale_group_size=GROUP_SIZE,
        weight_scale_type=WeightScaleType.GROUP,
        has_zero_point=False,
    )
    method = humming_method.HummingMethod
    method.prepare_layer_meta(
        layer=layer,
        shape_n=n,
        shape_k=logical_k,
        weight_schema=schema,
        input_schema=None,
        pad_n_to_multiple=256,
        pad_k_to_multiple=128,
        has_bias=torch.is_tensor(getattr(layer, "bias", None)),
        torch_dtype=params_dtype,
    )
    method.transform_humming_layer(layer)
    layer.humming_compute_config = '{"use_f16_accum": %s, "gemm_type": "dense"}' % (
        "true" if envs.SGLANG_HUMMING_USE_F16_ACCUM.get() else "false"
    )
    layer.humming_tuning_config = None
    if envs.SGLANG_HUMMING_DECODE_TUNING.get() == "cta2":
        from humming.tune import get_heuristics_config

        meta = method._get_meta(layer)
        configs = get_heuristics_config(
            layer_config=meta,
            use_f16_accum=envs.SGLANG_HUMMING_USE_F16_ACCUM.get(),
            gemm_type="dense",
        )
        layer.humming_tuning_config = json.dumps(
            [
                [
                    lo,
                    hi,
                    ({**config, "num_ctas_per_sm": 2} if lo < 32 <= hi else config),
                ]
                for lo, hi, config in configs
            ]
        )
    if getattr(layer, "locks", None) is None:
        layer.register_buffer(
            "locks", torch.zeros(1024, dtype=torch.int32, device=packed.device)
        )
    layer.is_humming_converted = True
    layer.gguf_humming_meta = {
        "shape_n": n,
        "shape_k": logical_k,
        "shards": len(shards),
    }
    logger.info(
        "GGUF Q4_0 converted to Humming W4A16: N=%d K=%d shards=%d",
        n,
        logical_k,
        len(shards),
    )
    return True


def record_module_memory(layer: nn.Module, converted: bool) -> None:
    target = os.environ.get("SGLANG_GGUF_HUMMING_MEM")
    if not target:
        return
    parts = {}
    storage_keys = {}
    for name, parameter in layer.named_parameters(recurse=False):
        if not torch.is_tensor(parameter):
            continue
        storage = parameter.untyped_storage()
        storage_key = (str(parameter.device), int(storage.data_ptr()))
        storage_keys[name] = storage_key
        parts[name] = {
            "tensor_bytes": int(parameter.numel() * parameter.element_size()),
            "storage_bytes": int(storage.nbytes()),
            "storage_ptr": int(storage.data_ptr()),
            "shape": list(parameter.shape),
            "dtype": str(parameter.dtype),
        }
    unique_storage_bytes = 0
    for name, storage_key in storage_keys.items():
        if storage_key not in _RECORDED_STORAGE_PTRS:
            _RECORDED_STORAGE_PTRS.add(storage_key)
            unique_storage_bytes += parts[name]["storage_bytes"]
    with open(target, "a") as handle:
        handle.write(
            json.dumps(
                {
                    "layer": getattr(layer, "prefix", "?"),
                    "converted": converted,
                    "unique_storage_bytes": unique_storage_bytes,
                    "parts": parts,
                }
            )
            + "\n"
        )


def apply_humming(layer: nn.Module, x: torch.Tensor, bias: torch.Tensor | None):
    from sglang.srt.layers.quantization import humming as humming_method

    output = humming_method.HummingMethod.forward_layer(
        layer=layer,
        inputs=x.reshape(-1, x.size(-1)),
        compute_config=layer.humming_compute_config,
        tuning_config=layer.humming_tuning_config,
    )
    output = output.view(*x.shape[:-1], output.shape[-1])
    return output if bias is None else output + bias
