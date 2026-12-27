"""The switch between the Python shingle matching and the shared Rust crate `mstar-match` in the optional `mstar_native`.

`MSTAR_MATCH_CORE=python|rust|auto` (default `auto`), the switch the analysis matchers already use, read on every call.
`auto` uses Rust when the module imports and has the shingle functions, and the Python code otherwise, silently. `rust`
raises `ImportError` when it cannot. `python` is the rollback.
"""

from __future__ import annotations

import os
from typing import Any

try:  # optional Rust core (mstar-py/README.md); only `MSTAR_MATCH_CORE=rust` raises when it is unusable
    from mstar_native import _core as _native
except ImportError:  # pragma: no cover - depends on the environment
    _native = None

_CHOICES = ("python", "rust", "auto")


def native() -> Any:
    """The native module to match with, or None for the Python code."""
    mode = (os.environ.get("MSTAR_MATCH_CORE") or "auto").strip().lower()
    if mode not in _CHOICES:
        raise ValueError(f"MSTAR_MATCH_CORE must be one of {'|'.join(_CHOICES)}, got {mode!r}")
    if mode == "python":
        return None
    core = _native if hasattr(_native, "shingle_match") else None
    if core is None and mode == "rust":
        raise ImportError("MSTAR_MATCH_CORE=rust, but mstar_native is missing or too old; build it with: "
                          "poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return core
