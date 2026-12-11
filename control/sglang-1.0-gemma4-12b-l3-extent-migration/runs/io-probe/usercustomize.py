"""Load the task-local I/O tracer when Python's system sitecustomize shadows it."""

import os
import runpy
from pathlib import Path

_trace_dir = os.environ.get("SGLANG_L3_IO_TRACE_DIR")
_trace_root = os.environ.get("SGLANG_L3_IO_TRACE_ROOT")
if _trace_dir and _trace_root:
    runpy.run_path(str(Path(__file__).with_name("sitecustomize.py")))
    os.environ["SGLANG_L3_IO_TRACE_LOADED"] = "1"
