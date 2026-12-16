#!/usr/bin/env python3
"""Run a T007-G script with narrowly appended optional Python dependencies.

The frozen Inspector runtime's venv lacks blake3, while the compatible M02
venv has it. Appending its site-packages leaves the active runtime's torch and
Inspector import precedence unchanged.
"""

import runpy
import sys
from pathlib import Path

fallback = Path("/home/ubuntu/venvs/sglang-v1.0-m02/lib/python3.12/site-packages")
if fallback.is_dir():
    sys.path.append(str(fallback))
if len(sys.argv) < 2:
    raise SystemExit("usage: run_with_fallback_deps.py SCRIPT [ARGS...]")
script = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(script, run_name="__main__")
