"""ForgeTwin connected multi-plant digital twin and manufacturing workbench."""
from __future__ import annotations

from . import _compat

__version__ = "3.0.0"

_compat.install()


def __getattr__(name: str):
    mod = _compat.resolve_attr(name)
    globals()[name] = mod
    return mod
