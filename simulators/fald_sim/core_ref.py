"""The pure-Python (numpy) reference of the FALD scene runner: the independent oracle for `fald-core`.

`run_scene` feeds a scene through `algorithm.Dimmer` the way `score.play` does (`lead_in` copies of frame 0, then every
frame). Scene names are those of `mstar_native.fald.scene_names()`: `still_*`, `scn_*`, `vid_*`; the two grain scenes
are not in the Rust core and are not listed here either. Use `core.py` (the `FALD_CORE` switch) from tools.
"""

from types import SimpleNamespace

import numpy as np

from . import patterns, scenarios, video
from .algorithm import Dimmer, Params, block_stats
from .core import identity_firmware
from .layout import DELL, Layout

NO_GRAIN = tuple(n for n in scenarios.SCENES if n not in ("grain", "dark_grain"))


def scene_names() -> list[str]:
    return [*(f"still_{n}" for n in patterns.STILLS), *(f"scn_{n}" for n in NO_GRAIN), *(f"vid_{n}" for n in video.SCENES)]


def stats_of(code: np.ndarray, layout: Layout = DELL) -> SimpleNamespace:
    avg, peak = block_stats(code, layout)
    return SimpleNamespace(avg=avg, max=peak)


def frames(name: str, layout: Layout = DELL) -> tuple[list, int]:
    """(per-frame statistics, lead_in) of a scene; each has `.avg` and `.max` (rows x columns int64). The `scn_*`
    scenes keep only the Dell's statistics, so other grids take `still_*` and `vid_*`."""
    kind, _, key = name.partition("_")
    if kind == "still" and key in patterns.STILLS:
        return [stats_of(patterns.STILLS[key](), layout)], 0
    if kind == "scn" and key in NO_GRAIN:
        if layout != DELL:
            raise ValueError(f"{name}: the pure-Python scn_* scenes are for the Dell grid only")
        sc = scenarios.SCENES[key]()
        return list(sc.frames), sc.lead_in
    if kind == "vid" and key in video.SCENES:
        return [stats_of(code, layout) for code in video.SCENES[key]()], 0
    raise ValueError(f"unknown scene {name!r} (see scene_names())")


def run_scene(name: str, params: Params | None = None, fw=None,
              layout: Layout = DELL) -> tuple[int, int, np.ndarray, np.ndarray]:
    """`(lead_in, frames, duty, status)`: duty (fed, rows, columns) int64, status (fed,) int64, for `lead_in + frames` fed frames."""
    stats, lead_in = frames(name, layout)
    dimmer = Dimmer(fw or identity_firmware(), params or Params(), layout=layout)
    fed = [stats[0]] * lead_in + stats
    out = [dimmer.frame(s) for s in fed]
    return lead_in, len(stats), np.array([d for d, _ in out], np.int64), np.array([s for _, s in out], np.int64)
