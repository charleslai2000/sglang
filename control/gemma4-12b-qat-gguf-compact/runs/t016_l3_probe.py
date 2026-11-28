#!/usr/bin/env python3
"""Same-process L3 round trip: repeat one long prompt with pools too small to hold it.

With a device pool and a host pool both smaller than the request, the second
request can only be served from the durable extent tier. Prints cached tokens
per pass and the storage dispositions found in the server log.
"""

from __future__ import annotations

import json
import os
import sys
import time

import requests

FILLER = (
    "The cache hierarchy keeps a token sequence on the device, then in host DRAM, "
    "then in the durable extent tier. Restoring it must reproduce the same logits. "
)
FILLER_TOKENS = 62


def wait_health(port: int, timeout: int = 900) -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if (
                session.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code
                == 200
            ):
                return session
        except requests.RequestException:
            pass
        time.sleep(2)
    raise SystemExit("server did not become healthy")


def main() -> None:
    port, out_path = int(sys.argv[1]), sys.argv[2]
    target = int(os.environ.get("T013_TARGET_TOKENS", "20000"))
    text = FILLER * max(1, target // FILLER_TOKENS)
    session = wait_health(port)
    passes = []
    for index in range(3):
        resp = session.post(
            f"http://127.0.0.1:{port}/generate",
            json={
                "text": text,
                "sampling_params": {
                    "temperature": 0.0,
                    "max_new_tokens": 8,
                    "ignore_eos": True,
                },
            },
            timeout=1800,
        )
        meta = resp.json().get("meta_info", {})
        passes.append(
            {
                "pass": index,
                "prompt_tokens": meta.get("prompt_tokens"),
                "cached_tokens": meta.get("cached_tokens"),
                "output_ids": meta.get("output_ids"),
            }
        )
        print(passes[-1], flush=True)
        time.sleep(5)
    log_path = os.environ.get("T013_SERVER_LOG")
    log = open(log_path, errors="ignore").read() if log_path else ""
    payload = {
        "target_tokens": target,
        "passes": passes,
        "log": {
            "storage_hit_1": log.count("storage_hit=1"),
            "extent_read": log.count("extent_read"),
            "restore_disposition": log.count("disposition=RESTORE"),
            "restore_recompute": log.count("restore_recompute"),
            "prefetch_issued": log.count("evt=prefetch_issued"),
        },
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as handle:
        json.dump(payload, handle, indent=1)
    print(json.dumps(payload["log"]))


if __name__ == "__main__":
    main()
