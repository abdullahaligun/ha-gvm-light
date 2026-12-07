"""Load the integration's pure modules without Home Assistant installed."""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "gvm_light"


def module(name: str):
    if "gvm_light" not in sys.modules:
        stub = types.ModuleType("gvm_light")
        stub.__path__ = [str(PKG)]
        sys.modules["gvm_light"] = stub
    return importlib.import_module(f"gvm_light.{name}")
