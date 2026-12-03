#!/usr/bin/env python3
import json, struct, sys
from pathlib import Path
import numpy as np

p = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
records = []
with p.open("rb") as f:
    while p.stat().st_size - f.tell() != 4 + 262144 * 4:
        name_len = struct.unpack("<I", f.read(4))[0]
        name = f.read(name_len).decode()
        typ = struct.unpack("<i", f.read(4))[0]
        ne = struct.unpack("<4q", f.read(32))
        size = struct.unpack("<Q", f.read(8))[0]
        blob = f.read(size)
        if len(blob) != size:
            raise RuntimeError(f"truncated record {name}")
        records.append((name, typ, ne, blob))
    n = struct.unpack("<i", f.read(4))[0]
    assert n == 262144
    logits = np.fromfile(f, dtype="<f4", count=n)
    np.save(out / "final_logits.npy", logits)
if len(records) < 48 or len(records) % 48:
    raise RuntimeError(
        f"cb_eval emitted {len(records)} outputs, not whole 48-layer passes"
    )
last = records[-48:]
for i, (name, typ, ne, blob) in enumerate(last):
    if name != f"l_out-{i}":
        raise RuntimeError(f"layer ordering mismatch: {i} {name}")
    dims = [v for v in ne[:2] if v > 0]
    h = dims[0]
    tokens = dims[1] if len(dims) > 1 else 1
    arr = np.frombuffer(blob, dtype="<f4")
    if h != 3840 or arr.size != h * tokens:
        raise RuntimeError(f"unexpected shape at {name}: {ne}")
    vec = arr[(tokens - 1) * h : tokens * h].copy()
    np.save(out / f"layer-{i:02d}.npy", vec)
    print(
        i,
        name,
        "tokens-in-final-batch",
        tokens,
        "last_hidden_width",
        len(vec),
        flush=True,
    )
(out / "manifest.json").write_text(
    json.dumps(
        {
            "source": str(p),
            "layer_count": 48,
            "cb_eval_layer_passes": len(records) // 48,
            "selected": "last output batch, final token hidden state per layer",
            "vocab": n,
            "final_logits": str(out / "final_logits.npy"),
        },
        indent=2,
    )
    + "\n"
)
