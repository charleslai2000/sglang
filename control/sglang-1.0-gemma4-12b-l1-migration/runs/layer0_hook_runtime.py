"""Runtime hook adapter importable from the repository's regular Python package."""

from pathlib import Path
import importlib.util

_probe_path = Path(__file__).with_name("layer0-operator-probe.py")
_spec = importlib.util.spec_from_file_location("m02_layer0_operator_probe", _probe_path)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load Layer 0 probe from {_probe_path}")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
layer0_hook_factory = _module.layer0_hook_factory
