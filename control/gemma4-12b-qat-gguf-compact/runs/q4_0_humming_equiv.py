#!/usr/bin/env python3
"""Is GGUF Q4_0 exactly representable in Humming's W4A16 schema?

llama.cpp Q4_0 stores, per 32-weight block, one fp16 scale ``d`` and 16 bytes of
packed nibbles: byte ``i`` holds weight ``i`` in its low nibble and weight
``i + 16`` in its high nibble, and the dequantised value is ``(q - 8) * d``.

Humming supports an integer weight with no zero point: ``s * scale``. Since
``q - 8`` for ``q in [0, 15]`` is exactly the signed 4-bit range ``[-8, 7]``, the
transform is a lossless bit flip (``q ^ 0x8``) plus a re-pack -- no
requantisation, no scale change, no extra tensor.

This script proves that on real checkpoint tensors, on CPU:
  * unpack the GGUF block to the llama.cpp value matrix (float32),
  * build the Humming inputs (s4 values, fp16 group-32 scales, no zero point),
  * dequantise through humming.utils.weight.dequantize_weight,
  * require bitwise equality.
"""

from __future__ import annotations

import struct
import sys

import numpy as np
import torch

GGUF = "/data/sglang-hicache/gemma4-12b/model/gemma-4-12b-it-qat-q4_0.gguf"

TENSORS = [
    "blk.0.attn_q.weight",
    "blk.5.attn_k.weight",  # full-attention layer (k == v)
    "blk.5.attn_q.weight",
    "blk.0.ffn_gate.weight",
    "blk.0.ffn_down.weight",
    "blk.47.attn_output.weight",
    "blk.47.ffn_down.weight",
]


class GGUFReader:
    """Minimal GGUF v3 reader: tensor infos plus the data section offsets."""

    def __init__(self, path: str) -> None:
        self.handle = open(path, "rb")
        magic = self.handle.read(4)
        assert magic == b"GGUF", magic
        (version,) = struct.unpack("<I", self.handle.read(4))
        assert version == 3, version
        (n_tensors,) = struct.unpack("<Q", self.handle.read(8))
        (n_kv,) = struct.unpack("<Q", self.handle.read(8))
        for _ in range(n_kv):
            self._read_string()
            self._skip_value(self._read_u32())
        self.tensors = {}
        for _ in range(n_tensors):
            name = self._read_string()
            n_dims = self._read_u32()
            dims = [self._read_u64() for _ in range(n_dims)]
            ggml_type = self._read_u32()
            offset = self._read_u64()
            self.tensors[name] = (tuple(dims), ggml_type, offset)
        self.alignment = 32
        pos = self.handle.tell()
        self.data_start = (pos + self.alignment - 1) // self.alignment * self.alignment

    def _read_string(self) -> str:
        (length,) = struct.unpack("<Q", self.handle.read(8))
        return self.handle.read(length).decode("utf-8", "replace")

    def _read_u32(self) -> int:
        return struct.unpack("<I", self.handle.read(4))[0]

    def _read_u64(self) -> int:
        return struct.unpack("<Q", self.handle.read(8))[0]

    def _skip_value(self, vtype: int) -> None:
        sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
        if vtype == 8:
            self._read_string()
        elif vtype == 9:
            elem = self._read_u32()
            (count,) = struct.unpack("<Q", self.handle.read(8))
            for _ in range(count):
                self._skip_value(elem)
        else:
            self.handle.read(sizes[vtype])

    def read_q4_0(self, name: str) -> tuple[np.ndarray, np.ndarray, tuple[int, ...]]:
        dims, ggml_type, offset = self.tensors[name]
        assert ggml_type == 2, f"{name} is ggml type {ggml_type}, not Q4_0"
        n_elems = int(np.prod(dims))
        self.handle.seek(self.data_start + offset)
        raw = self.handle.read(n_elems // 32 * 18)
        blocks = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 18)
        scales = blocks[:, :2].copy().view(np.float16).reshape(-1).astype(np.float32)
        quants = blocks[:, 2:]
        low = quants[:, :16] & 0x0F
        high = quants[:, :16] >> 4
        values = np.concatenate([low, high], axis=1).reshape(len(blocks), 32)
        return values.astype(np.int16), scales, dims   # raw nibbles 0..15


def main() -> None:
    from humming import dtypes
    from humming.utils.weight import dequantize_weight

    reader = GGUFReader(GGUF)
    results = []
    for name in TENSORS:
        raw, scales, dims = reader.read_q4_0(name)
        n_rows = dims[1] if len(dims) == 2 else dims[0]
        blocks_per_row = raw.size // n_rows // 32
        q = torch.from_numpy(raw.reshape(n_rows, blocks_per_row * 32)).to(torch.int32)
        scale = torch.from_numpy(scales.reshape(n_rows, blocks_per_row)).to(
            torch.float16
        )

        reference = (q.to(torch.float32) - 8.0) * scale.to(
            torch.float32
        ).repeat_interleave(32, dim=1)
        # Humming dequantises an unsigned 4-bit weight as ``q - 8`` -- exactly the
        # llama.cpp rule -- so the raw Q4_0 nibbles go in unchanged.
        got = dequantize_weight(q, scale.cuda(), None, None, dtypes.uint4)
        got_cpu = got.to(torch.float32).cpu()
        exact = torch.equal(got_cpu, reference)
        results.append(
            {
                "tensor": name,
                "shape": list(dims),
                "blocks": int(len(scales)),
                "bitwise_equal": exact,
                "max_abs_diff": float((got_cpu - reference).abs().max()),
            }
        )
        print(results[-1], flush=True)
    ok = all(r["bitwise_equal"] for r in results)
    print("EQUIVALENT" if ok else "NOT_EQUIVALENT")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
