#!/usr/bin/env python3
"""Resumable single-file HF download over the local HTTP proxy.

The proxy drops long-lived connections mid-transfer, so fetch in bounded ranges:
each request asks for at most ``CHUNK`` bytes with a connect/read timeout, the
bytes are appended to the target file, and a failure simply restarts from the
current file size. Verifies size and sha256 at the end.

Usage: fetch_hf_file.py <repo> <path-in-repo> <dest> [sha256]
"""

from __future__ import annotations

import hashlib
import os
import sys
import time

import requests

CHUNK = 192 * 1024 * 1024
TIMEOUT = (20, 120)


def expected_size(repo: str, filename: str, session: requests.Session) -> int:
    resp = session.get(
        f"https://huggingface.co/api/models/{repo}/tree/main", timeout=TIMEOUT
    )
    resp.raise_for_status()
    for entry in resp.json():
        if entry["path"] == filename:
            return int(entry["size"])
    raise SystemExit(f"{filename} not found in {repo}")


def main() -> None:
    repo, filename, dest = sys.argv[1:4]
    want_sha = sys.argv[4] if len(sys.argv) > 4 else None
    url = f"https://huggingface.co/{repo}/resolve/main/{filename}"

    session = requests.Session()
    total = expected_size(repo, filename, session)
    have = os.path.getsize(dest) if os.path.exists(dest) else 0
    print(f"target {dest}: {total} bytes, have {have}", flush=True)

    stalls = 0
    while have < total:
        end = min(have + CHUNK - 1, total - 1)
        headers = {"Range": f"bytes={have}-{end}"}
        try:
            with session.get(
                url, headers=headers, stream=True, timeout=TIMEOUT, allow_redirects=True
            ) as resp:
                if resp.status_code == 200:
                    # The server ignored the range request and sends the whole
                    # body from byte 0: everything already on disk is void.
                    mode = "wb"
                    print("server ignored Range, restarting file", flush=True)
                elif resp.status_code == 206:
                    mode = "ab"
                    content_range = resp.headers.get("Content-Range", "")
                    start = content_range.split(" ")[-1].split("-")[0]
                    if start and int(start) != have:
                        raise RuntimeError(f"Content-Range start {start} != {have}")
                else:
                    raise RuntimeError(f"HTTP {resp.status_code}")
                written = 0
                with open(dest, mode) as handle:
                    for block in resp.iter_content(1024 * 1024):
                        if not block:
                            continue
                        handle.write(block)
                        written += len(block)
                have = os.path.getsize(dest)
                if written == 0:
                    raise RuntimeError("empty body")
                stalls = 0
                print(f"{have}/{total} ({100 * have / total:.1f}%)", flush=True)
        except Exception as exc:  # noqa: BLE001 - network retry loop
            stalls += 1
            print(f"retry after error ({stalls}): {exc}", flush=True)
            if stalls > 200:
                raise
            time.sleep(min(2 * stalls, 15))

    size = os.path.getsize(dest)
    print(f"size {size} (expected {total})", flush=True)
    if size != total:
        raise SystemExit("size mismatch")
    if want_sha:
        digest = hashlib.sha256()
        with open(dest, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 24), b""):
                digest.update(block)
        got = digest.hexdigest()
        print(f"sha256 {got} (expected {want_sha})", flush=True)
        if got != want_sha:
            raise SystemExit("sha256 mismatch")
    print("DOWNLOAD_OK", flush=True)


if __name__ == "__main__":
    main()
