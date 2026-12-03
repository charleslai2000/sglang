#!/usr/bin/env python3
import json, sys
from pathlib import Path

A = json.load(open(sys.argv[1]))["cases"]
C = json.load(open(sys.argv[2]))["cases"]
out = []
for i in (0, 2, 14):
    a = A[i]
    c = C[i]
    ap = a["output_ids"]
    cp = c["output_ids"]
    pos = next(k for k, (x, y) in enumerate(zip(ap, cp)) if x != y)
    row = {
        "index": i,
        "subject": a["subject"],
        "doc_id": a["doc_id"],
        "first_divergence": pos,
        "a_token": ap[pos],
        "c_token": cp[pos],
        "common_prefix_length": pos,
        "a_finish": a["finish_reason"],
        "c_finish": c["finish_reason"],
        "a_stop": a.get("stopping_word"),
        "c_stop": c.get("stop_reason"),
    }
    for arm, ids, pre in [
        ("a", ap, "/data/sglang-hicache/gemma4-12b/runs/t0212/a-probe-r1"),
        ("c", cp, "/data/sglang-hicache/gemma4-12b/runs/t0212/c-probe-r2"),
    ]:
        row[arm + "_len"] = len(ids)
        row[arm + "_tail"] = ids[-10:]
        for token in (1, 50, 106, 258882, 258883):
            if token in ids:
                row.setdefault(arm + "_special_ids", {})[str(token)] = ids.index(token)
    print(json.dumps(row, sort_keys=True))
    out.append(row)
Path(sys.argv[3]).write_text(json.dumps(out, indent=2) + "\n")
