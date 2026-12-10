from __future__ import annotations

import importlib.util
from collections.abc import Callable
from pathlib import Path

from nautilus_bridge.alphas.forecast_runtime import AlphaFn
from nautilus_bridge.alphas.forecast_runtime import VolatilityModel

ALPHA_FUNCTION = "alpha"
VOLATILITY_FUNCTION = "volatility"


def load_alpha(path: str) -> AlphaFn:
    return _load_function(path, ALPHA_FUNCTION, "Alpha")


def load_volatility_model(path: str) -> VolatilityModel:
    return _load_function(path, VOLATILITY_FUNCTION, "Volatility model")


def _load_function(path: str, name: str, kind: str) -> Callable:
    file = Path(path)
    spec = importlib.util.spec_from_file_location(file.stem, file)
    if spec is None or spec.loader is None:
        raise ValueError(f"Cannot load {kind.lower()} file {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    function = getattr(module, name, None)
    if not callable(function):
        raise ValueError(f"{kind} file {path} must define a function named {name!r}")
    return function
