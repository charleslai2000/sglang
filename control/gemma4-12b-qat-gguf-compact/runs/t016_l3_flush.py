#!/usr/bin/env python3
"""Does the L3 read path work in the same process, after a device/host flush?

Sequence: long request (fills L1/L2, write-through fills L3) -> /flush_cache
(device and host tiers only) -> same request again. A restore here means the L3
read path is healthy and only cold-start discovery is in question.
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
    base = f"http://127.0.0.1:{port}"

    def gen(stage: str) -> dict:
        resp = session.post(
            base + "/generate",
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
        payload = resp.json()
        if "error" in payload:
            return {"stage": stage, "error": str(payload["error"])[:200]}
        meta = payload.get("meta_info", {})
        return {
            "stage": stage,
            "prompt_tokens": meta.get("prompt_tokens"),
            "cached_tokens": meta.get("cached_tokens"),
        }

    passes = [gen("cold")]
    flush = session.post(base + "/flush_cache", json={}, timeout=120)
    passes.append(
        {"stage": "flush", "status": flush.status_code, "body": flush.text[:200]}
    )
    time.sleep(5)
    passes.append(gen("after_flush"))
    log_path = os.environ.get("T013_SERVER_LOG")
    log = open(log_path, errors="ignore").read() if log_path else ""
    payload = {
        "passes": passes,
        "log": {
            "extent_read": log.count("extent_read"),
            "restore_disposition": log.count("disposition=RESTORE"),
            "restore_recompute": log.count("restore_recompute"),
            "prefetch_issued": log.count("evt=prefetch_issued"),
        },
    }
    with open(out_path, "w") as handle:
        json.dump(payload, handle, indent=1)
    print(json.dumps(payload, indent=1)[:900])


if __name__ == "__main__":
    main()
