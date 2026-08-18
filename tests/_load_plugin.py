"""Load the single-file Orca plugin under a minimal documented API stub."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path


class _ExecutionResult:
    @staticmethod
    def success(data=""):
        return {"status": "success", "data": data}

    @staticmethod
    def skipped(message=""):
        return {"status": "skipped", "message": message}

    @staticmethod
    def failure(status, message, data=""):
        return {"status": status, "message": message, "data": data}


def load_plugin(plater=None, model=None, preset_bundle=None):
    fake_orca = types.ModuleType("orca")
    fake_orca.base = object
    fake_orca.plugin = lambda cls: cls
    fake_orca.register_capability = lambda capability: capability
    fake_orca.ExecutionResult = _ExecutionResult
    fake_orca.PluginResult = types.SimpleNamespace(RecoverableError="recoverable-error")
    fake_orca.script = types.SimpleNamespace(ScriptPluginCapabilityBase=object)
    fake_orca.host = types.SimpleNamespace(
        plater=lambda: plater,
        model=lambda: model,
        preset_bundle=lambda: preset_bundle,
    )
    fake_orca.slicing = types.SimpleNamespace(
        SlicingPipelineCapabilityBase=object,
        Step=types.SimpleNamespace(
            posSlice="post-slice",
            psSkirtBrim="skirt-brim",
            psGCodePostProcess="post-process",
        ),
    )
    fake_orca._registered_capabilities = []
    fake_orca.register_capability = fake_orca._registered_capabilities.append
    sys.modules["orca"] = fake_orca

    path = Path(__file__).parents[1] / "plugin" / "gkp_orcaslicer_bridge.py"
    spec = importlib.util.spec_from_file_location("gkp_orcaslicer_bridge", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module
