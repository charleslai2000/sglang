"""Verify auxiliary and GGUF torch ops in the parent and a spawned process."""

import json
import multiprocessing as mp
import os
import torch

# CUDA architecture detection in the extension loader is skipped in this offline
# validation because this test host is not reserving the GPU for a workload. Load
# the exact production-selected GGUF binary explicitly in each process.


def inspect_ops(queue):
    import sgl_kernel

    queue.put(
        {
            "pid": __import__("os").getpid(),
            "all_layer": str(
                torch.ops.sgl_kernel.transfer_kv_all_layer_direct_lf_pf.default._schema
            ),
            "per_layer": str(
                torch.ops.sgl_kernel.transfer_kv_per_layer_direct_pf_lf.default._schema
            ),
            "gguf": str(torch.ops.sgl_kernel.ggml_mul_mat_a8.default._schema),
        }
    )


if __name__ == "__main__":
    import sgl_kernel

    parent = {
        "pid": __import__("os").getpid(),
        "all_layer": str(
            torch.ops.sgl_kernel.transfer_kv_all_layer_direct_lf_pf.default._schema
        ),
        "per_layer": str(
            torch.ops.sgl_kernel.transfer_kv_per_layer_direct_pf_lf.default._schema
        ),
        "gguf": str(torch.ops.sgl_kernel.ggml_mul_mat_a8.default._schema),
    }
    queue = mp.get_context("spawn").Queue()
    child = mp.get_context("spawn").Process(target=inspect_ops, args=(queue,))
    child.start()
    spawned = queue.get(timeout=30)
    child.join(timeout=30)
    if child.exitcode != 0:
        raise SystemExit(f"spawned child failed: {child.exitcode}")
    if parent.keys() != spawned.keys() or any(
        parent[key] != spawned[key] for key in ("all_layer", "per_layer", "gguf")
    ):
        raise SystemExit(f"parent/child operator mismatch: {parent} vs {spawned}")
    print(json.dumps({"parent": parent, "spawned": spawned}, indent=2))
