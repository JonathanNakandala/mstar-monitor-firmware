"""FALD core (Rust `fald-core`) for Python: plain-Python helpers over `mstar_native._core` (no numpy).

Zone maps are `bytes`: statistics in as one `u8` per zone (row-major), duty out as one little-endian `u16` per zone; the
grid is the Dell's 24 x 16 unless `cols` and `rows` say otherwise. Curve tables
are 256 little-endian `u16`. `run_scene` feeds a whole scene (lead-in copies of frame 0, then every frame) through a
fresh `Dimmer` and returns the duty of every fed frame. The switch (`FALD_CORE`) and the Python reference are in
`simulators/fald_sim/core.py`.
"""

from __future__ import annotations

import dataclasses
import struct
import sys
from array import array
from collections.abc import Iterable, Sequence
from typing import Any

from mstar_native import _core
from mstar_native._core import Dimmer, scene_checksums, scene_info, scene_names
from mstar_native._core import run_scene as _run_scene

__all__ = ["GRIDS", "ZONES", "Dimmer", "duty_array", "pack_curves", "pack_params", "pack_table", "run_scene",
           "scene_checksums", "scene_info", "scene_names"]

ZONES = 16 * 24
GRIDS = getattr(_core, "GRIDS", False)  # whether the built module takes a zone grid


def pack_table(values: Iterable[int]) -> bytes:
    """256 table entries as little-endian u16."""
    vals = list(values)
    if len(vals) != 256:
        raise ValueError(f"a curve table has 256 entries, got {len(vals)}")
    return struct.pack("<256H", *vals)


def pack_curves(curves: Sequence[Iterable[int] | None] | None) -> list[bytes | None] | None:
    """A firmware curve list (16 slots, `None` = identity) as bytes."""
    return None if curves is None else [None if t is None else pack_table(t) for t in curves]


def pack_params(params: Any = None) -> dict[str, Any] | None:
    """A `Params` dataclass (or mapping) as the dict the native module takes; explicit curve tables become bytes."""
    if params is None:
        return None
    d = dataclasses.asdict(params) if dataclasses.is_dataclass(params) else dict(params)
    for key in ("input_curve", "output_curve"):
        if isinstance(d.get(key), (tuple, list)) or hasattr(d.get(key), "tolist"):
            d[key] = pack_table(int(v) for v in d[key])
    if "weights" in d:
        d["weights"] = tuple(int(v) for v in d["weights"])
    return d


def duty_array(data: bytes) -> array:
    """Duty bytes as an `array('H')` (host order)."""
    a = array("H")
    a.frombytes(data)
    if sys.byteorder == "big":
        a.byteswap()
    return a


def run_scene(name: str, params: Any = None, input_curves: Sequence | None = None,
              output_curves: Sequence | None = None, cols: int = 24, rows: int = 16) -> tuple[int, int, bytes, bytes]:
    """`(lead_in, frames, duty, status)` of scene `name`; `params` may be a `Params` dataclass or a mapping."""
    grid = () if (cols, rows) == (24, 16) else (cols, rows)
    return _run_scene(name, pack_params(params), pack_curves(input_curves), pack_curves(output_curves), *grid)

