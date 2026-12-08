"""Temporary opt-in adapter for M02 Layer-0 hook diagnostics."""

import importlib.util
from pathlib import Path

_probe = (
    Path(__file__).resolve().parents[5]
    / "control/sglang-1.0-gemma4-12b-l1-migration/runs/layer0-operator-probe.py"
)
_spec = importlib.util.spec_from_file_location("m02_layer0_operator_probe", _probe)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load M02 Layer-0 probe from {_probe}")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
layer0_hook_factory = _module.layer0_hook_factory
