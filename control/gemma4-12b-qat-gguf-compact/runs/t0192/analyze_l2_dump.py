#!/usr/bin/env python3
"""Analyse SGLANG_DIAG_DUMP_PAGES dumps of an L2 residency run.

The diagnostic writes one ``.pt`` per small node at backup-ack time with raw
uint8 views of

  dev_k_l0 / dev_v_l0   device layer-0 K/V rows for the node's device slots
  host_pages            the flat host pages for the dumped host indices
  pages                 which page offsets were dumped (first and last)

and one ``identity.json`` with the host pool group entries, their layouts and
the device pool identity. This script checks, per dumped page, whether the
device row of that token appears verbatim inside its host page, which answers:

  * does the D->H copy of that page hold the token's KV (offset found), and
  * if not, is the content some other page's KV (shift) or absent (stale).

Read-only: it opens the dumps and prints a report.
"""

from __future__ import annotations

import argparse
import glob
import json
import os


def _load(path):
    import torch

    return torch.load(path, map_location="cpu", weights_only=False)


def _find(haystack, needle):
    """Offsets where ``needle`` occurs in the uint8 ``haystack``."""
    h = haystack.reshape(-1)
    n = needle.reshape(-1)
    if n.numel() == 0 or h.numel() < n.numel():
        return []
    head = n[0].item()
    starts = (h[: h.numel() - n.numel() + 1] == head).nonzero().flatten()
    out = []
    for start in starts.tolist():
        if bool((h[start : start + n.numel()] == n).all()):
            out.append(int(start))
    return out


def analyse(rec):
    n = int(rec["n"])
    dev_k = rec["dev_k_l0"]
    dev_v = rec["dev_v_l0"]
    per_token = dev_k.numel() // n
    per_token_v = dev_v.numel() // n
    rows = []
    for pos, host_page in enumerate(rec["host_pages"]):
        idx = int(rec["pages"][pos])
        k_row = dev_k[idx * per_token : (idx + 1) * per_token]
        v_row = dev_v[idx * per_token_v : (idx + 1) * per_token_v]
        rows.append(
            {
                "page": idx,
                "host_index": int(rec["host"][idx]),
                "device_index": int(rec["dev"][idx]),
                "k_offsets": _find(host_page, k_row),
                "v_offsets": _find(host_page, v_row),
                "host_page_bytes": int(host_page.numel()),
            }
        )
    return {
        "node": int(rec["node"]),
        "stage": rec.get("stage"),
        "n": n,
        "per_token_k_bytes": int(per_token),
        "per_token_v_bytes": int(per_token_v),
        "rows": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.dump, "*.pt")))
    if not files:
        raise SystemExit(f"no dumps under {args.dump}")
    identity = None
    ident_path = os.path.join(args.dump, "identity.json")
    if os.path.exists(ident_path):
        with open(ident_path) as handle:
            identity = json.load(handle)

    report = {"dump": args.dump, "files": len(files), "identity": identity, "nodes": []}
    for path in files:
        info = analyse(_load(path))
        report["nodes"].append(info)
        print(
            f"{info['stage']:6s} node={info['node']:6d} n={info['n']:4d} "
            f"k_row={info['per_token_k_bytes']}B v_row={info['per_token_v_bytes']}B"
        )
        for row in info["rows"]:
            status = "OK" if row["k_offsets"] and row["v_offsets"] else "MISMATCH"
            print(
                f"        page={row['page']:4d} dev={row['device_index']:7d} "
                f"host={row['host_index']:7d} {status:8s} "
                f"k_at={row['k_offsets'][:3]} v_at={row['v_offsets'][:3]} "
                f"page_bytes={row['host_page_bytes']}"
            )

    tail = [
        n
        for n in report["nodes"]
        if n["n"] >= 32 and any(r["page"] == n["n"] - 1 for r in n["rows"])
    ]
    if tail:
        last = tail[-1]
        row = next(r for r in last["rows"] if r["page"] == last["n"] - 1)
        report["final_page_verdict"] = {
            "node": last["node"],
            "page": row["page"],
            "copied": bool(row["k_offsets"] and row["v_offsets"]),
            "k_offsets": row["k_offsets"],
            "v_offsets": row["v_offsets"],
        }
        print("\nfinal page:", json.dumps(report["final_page_verdict"]))

    if args.out:
        with open(args.out, "w") as handle:
            json.dump(report, handle, indent=2)
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
