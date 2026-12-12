"""Load the task-local v1.0 KV transfer registrations in each Python process."""

import os

_aux_library = os.environ.get("SGLANG_KVCACHEIO_AUX_PATH")
if _aux_library:
    import torch

    torch.ops.load_library(_aux_library)
