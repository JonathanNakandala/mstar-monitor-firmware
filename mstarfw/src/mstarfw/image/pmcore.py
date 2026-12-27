"""The switch between the Python byte loops of the PM bank detectors and the shared Rust ones in the optional `mstar_native`.

`MSTAR_PM_CORE=python|rust|auto` (default `auto`), read on every call. `auto` uses Rust when the module imports and has
the `pmscan_*` functions, and the Python code otherwise, silently (a module built before them lacks them). `rust` raises
`ImportError` when it cannot. `python` is the rollback.

A bad value raises `RuntimeError`, not `ValueError`: callers of the detectors treat `ValueError` as "no banks found",
which would drop the key masks without a word.
"""

from __future__ import annotations

import os
from typing import Any

try:  # optional Rust core (mstar-py/README.md); only `MSTAR_PM_CORE=rust` raises when it is unusable
    from mstar_native import _core as _native
except ImportError:  # pragma: no cover - depends on the environment
    _native = None

_CHOICES = ("python", "rust", "auto")


def native() -> Any:
    """The native module to scan with, or None for the Python code."""
    mode = (os.environ.get("MSTAR_PM_CORE") or "auto").strip().lower()
    if mode not in _CHOICES:
        raise RuntimeError(f"MSTAR_PM_CORE must be one of {'|'.join(_CHOICES)}, got {mode!r}")
    if mode == "python":
        return None
    core = _native if hasattr(_native, "pmscan_windows") else None
    if core is None and mode == "rust":
        raise ImportError("MSTAR_PM_CORE=rust, but mstar_native is missing or too old; build it with: "
                          "poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return core


def as_bytes(data) -> bytes:
    """`data` as the `bytes` the native functions take (no copy when it already is)."""
    return data if type(data) is bytes else bytes(data)
