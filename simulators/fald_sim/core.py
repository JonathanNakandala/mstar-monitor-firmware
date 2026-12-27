"""The FALD model, Rust or Python: one switch for the tools.

`FALD_CORE=python|rust|auto` (default `auto`: Rust when `mstar_native` imports, silent fallback to Python; `rust`
without the module raises `ImportError`). Per-function overrides: `FALD_CORE_STEP` (the `Dimmer`) and
`FALD_CORE_RUN_SCENE`. The pure-Python path (`algorithm.py`, `core_ref.py`) stays as the independent oracle and the
fallback; tests compare the two. `active_cores()` reports the choice, `reselect(environ)` repeats it.

Both cores take and return numpy arrays: zone maps (rows, columns) int64, duty of a scene (fed, rows, columns) int64;
the zone grid is a `layout.Layout`, by default the Dell's 24 x 16. Firmware is
anything with `input_curves` / `output_curves` (16 slots of 256-entry tables or `None`), as `firmware.load()` gives.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from types import SimpleNamespace

import numpy as np

from .algorithm import Dimmer as _PyDimmer
from .algorithm import Params, block_stats
from .layout import DELL, Layout

try:
    from mstar_native import fald as _native

    _ERROR: str | None = None
except ImportError as exc:  # pragma: no cover - depends on the environment
    _native = None
    _ERROR = f"{type(exc).__name__}: {exc}"

NAMES = ("step", "run_scene")
_CHOICES = ("python", "rust", "auto")
DEFAULTS = {"step": "auto", "run_scene": "auto"}  # Rust when it is built, else Python
SHAPE = DELL.shape


def _mode(name: str, environ: Mapping[str, str]) -> str:
    mode = (environ.get(f"FALD_CORE_{name.upper()}") or environ.get("FALD_CORE") or DEFAULTS[name]).strip().lower()
    if mode not in _CHOICES:
        raise ValueError(f"FALD_CORE for {name} must be one of {'|'.join(_CHOICES)}, got {mode!r}")
    if mode == "python" or (mode == "auto" and _native is None):
        return "python"
    if _native is None:
        raise ImportError(f"FALD_CORE=rust for {name}, but mstar_native.fald is not importable ({_ERROR}); "
                          "build it with: poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return "rust"


_ACTIVE = {n: _mode(n, os.environ) for n in NAMES}


def reselect(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Choose the cores again (from `environ`, default the process environment); returns `active_cores()`."""
    global _ACTIVE
    _ACTIVE = {n: _mode(n, os.environ if environ is None else environ) for n in NAMES}
    return active_cores()


def active_cores() -> dict[str, str]:
    return dict(_ACTIVE)


def _zones(a) -> bytes:
    return np.ascontiguousarray(a, np.uint8).tobytes()


class _RustDimmer:
    """The Rust `Dimmer` behind the numpy interface of `algorithm.Dimmer.frame/steady` (stats object or two arrays)."""

    def __init__(self, params: Params, fw, layout: Layout = DELL) -> None:
        self.layout = layout
        args = (_native.pack_params(params), _native.pack_curves(fw.input_curves if fw else None),
                _native.pack_curves(fw.output_curves if fw else None))
        self._d = _native.Dimmer(*args) if layout == DELL else _native.Dimmer(*args, layout.cols, layout.rows)

    def _out(self, result) -> tuple[np.ndarray, int]:
        duty, status = result
        return np.frombuffer(duty, "<u2").astype(np.int64).reshape(self.layout.shape), status

    def _stats(self, stats) -> tuple[bytes, bytes]:
        if isinstance(stats, np.ndarray):  # a 2160 x 3840 code array, as `algorithm.Dimmer` takes too
            return tuple(_zones(z) for z in block_stats(stats, self.layout))
        return _zones(stats.avg), _zones(stats.max)

    def frame(self, stats) -> tuple[np.ndarray, int]:
        return self._out(self._d.step(*self._stats(stats)))

    step = frame

    def steady(self, stats) -> tuple[np.ndarray, int]:
        return self._out(self._d.steady(*self._stats(stats)))


def identity_firmware() -> SimpleNamespace:
    """Curve lists with every slot the identity (no firmware tables)."""
    return SimpleNamespace(input_curves=(None,) * 16, output_curves=(None,) * 16)


def has_grids() -> bool:
    """False when an older build of `mstar_native` is installed, which only knows the Dell's grid."""
    return _native is not None and hasattr(_native, "GRIDS")


def make_dimmer(params: Params | None = None, fw=None, layout: Layout = DELL):
    """A dimmer with `.frame(stats)` / `.steady(stats)` -> (duty (rows, columns) int64, status); `stats` has `.avg`, `.max`."""
    params = params or Params()
    if _ACTIVE["step"] == "rust":
        if layout == DELL or has_grids():
            return _RustDimmer(params, fw, layout)
    return _PyDimmer(fw or identity_firmware(), params, layout=layout)


def scene_names() -> list[str]:
    from . import (
        core_ref,  # lazy: core_ref imports video, which imports calibrate, which imports this module
    )

    return core_ref.scene_names()


def run_scene(name: str, params: Params | None = None, fw=None,
              layout: Layout = DELL) -> tuple[int, int, np.ndarray, np.ndarray]:
    """`(lead_in, frames, duty, status)` of a whole scene (see `core_ref.run_scene`); Rust generates the pictures too."""
    if _ACTIVE["run_scene"] == "python" or (layout != DELL and not has_grids()):
        from . import core_ref  # lazy, see scene_names

        return core_ref.run_scene(name, params, fw, layout)
    grid = () if layout == DELL else (layout.cols, layout.rows)
    lead_in, n, duty, status = _native.run_scene(name, params or Params(), fw.input_curves if fw else None,
                                                 fw.output_curves if fw else None, *grid)
    fed = lead_in + n
    return (lead_in, n, np.frombuffer(duty, "<u2").astype(np.int64).reshape(fed, *layout.shape),
            np.frombuffer(status, np.uint8).astype(np.int64))
