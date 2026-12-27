"""The switch between the Python AEON decoding loops and the shared Rust decoder in the optional `mstar_native`.

`MSTAR_ISA_CORE=python|rust|auto` (default `auto`), read on every call. `auto` uses Rust when the module imports and has
the decoder functions, and the Python code otherwise, silently (a module built before them lacks them). `rust` raises
`ImportError` when it cannot. `python` is the rollback.
"""

from __future__ import annotations

import os
from typing import Any

try:  # optional Rust core (mstar-py/README.md); only `MSTAR_ISA_CORE=rust` raises when it is unusable
    from mstar_native import _core as _native
except ImportError:  # pragma: no cover - depends on the environment
    _native = None

_CHOICES = ("python", "rust", "auto")


def native() -> Any:
    """The native module to decode with, or None for the Python code."""
    mode = (os.environ.get("MSTAR_ISA_CORE") or "auto").strip().lower()
    if mode not in _CHOICES:
        raise ValueError(f"MSTAR_ISA_CORE must be one of {'|'.join(_CHOICES)}, got {mode!r}")
    if mode == "python":
        return None
    core = _native if hasattr(_native, "AeonIsa") else None
    if core is None and mode == "rust":
        raise ImportError("MSTAR_ISA_CORE=rust, but mstar_native is missing or too old; build it with: "
                          "poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return core
