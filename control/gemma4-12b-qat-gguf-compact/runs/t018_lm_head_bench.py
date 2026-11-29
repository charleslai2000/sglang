#!/usr/bin/env python3
"""T018: what does the tied LM head (Q6_K, 262,144 x 3840) cost per decode step?

The head is the checkpoint's token embedding, served packed (Q6_K) and tied to the
output projection, so its cost is a `mul_mat_q6_K` with N=262,144. This measures it
directly at the batch sizes the deployment uses, on the real tensor from the GGUF,
with the production kernel (`fused_mul_mat_gguf`) and dtype.
"""

from __future__ import annotations

import json
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from q4_0_humming_equiv import GGUF, GGUFReader  # noqa: E402

OUT = os.environ.get(
    "T018_LM_HEAD_OUT", "/data/sglang-hicache/gemma4-12b/runs/t018-lm-head.json"
)
BATCHES = [
    int(x) for x in os.environ.get("T018_LM_HEAD_BATCHES", "1,8,16,32").split(",")
]
TENSOR = os.environ.get("T018_LM_HEAD_TENSOR", "token_embd.weight")


def main() -> None:
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    from gguf import GGML_QUANT_SIZES

    from sglang.srt.layers.quantization.gguf import fused_mul_mat_gguf

    reader = GGUFReader(GGUF)
    dims, ggml_type, offset = reader.tensors[TENSOR]
    block_size, type_size = GGML_QUANT_SIZES[ggml_type]
    n_elems = int(np.prod(dims))
    reader.handle.seek(reader.data_start + offset)
    raw = np.frombuffer(
        reader.handle.read(n_elems // block_size * type_size), dtype=np.uint8
    )
    rows = int(dims[1]) if len(dims) == 2 else int(dims[0])
    qweight = torch.from_numpy(raw.copy()).view(torch.uint8).cuda()
    qweight = qweight.reshape(rows, -1).contiguous()
    hidden = qweight.shape[1] // type_size * block_size
    print(
        f"head: tensor={TENSOR} type={ggml_type} rows={rows} hidden={hidden} "
        f"bytes={qweight.numel()}",
        flush=True,
    )

    results = {
        "tensor": TENSOR,
        "rows": rows,
        "hidden": hidden,
        "qtype": int(ggml_type),
        "weight_bytes": int(qweight.numel()),
        "batches": {},
    }
    for batch in BATCHES:
        x = torch.randn(batch, hidden, device="cuda", dtype=torch.bfloat16) * 0.5
        for _ in range(3):
            fused_mul_mat_gguf(x, qweight, ggml_type)
        torch.cuda.synchronize()
        repeats = 20
        start = time.perf_counter()
        for _ in range(repeats):
            out = fused_mul_mat_gguf(x, qweight, ggml_type)
        torch.cuda.synchronize()
        elapsed = (time.perf_counter() - start) / repeats
        # Effective bandwidth: the head streams its whole packed tensor per step.
        gbs = qweight.numel() / elapsed / 1e9
        results["batches"][str(batch)] = {
            "ms_per_step": round(elapsed * 1e3, 3),
            "effective_gbs": round(gbs, 1),
            "logits_shape": list(out.shape),
        }
        print(
            f"batch={batch:>2} {elapsed * 1e3:7.3f} ms  {gbs:6.1f} GB/s  out={tuple(out.shape)}",
            flush=True,
        )
        del x, out
    with open(OUT, "w") as handle:
        json.dump(results, handle, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
