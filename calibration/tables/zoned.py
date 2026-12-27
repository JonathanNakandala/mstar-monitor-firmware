"""The 3D table of the Reference zoned mode: local dimming on, up to 850 cd/m2, patches of 25 % of the screen.

The model knows only a steady backlight. Here the light is also multiplied by what the backlight does with the picture, `backlight`:
a curve of the strongest channel and a share for each channel, fitted to the readings. Then the readings of the latest rounds say
what is still missed, and the table is filled as for Reference, without its second pass."""

from dataclasses import dataclass

import numpy as np
from liveloop import cube_axis
from liveloop.colour import itp, pq_nits
from liveloop.cube import Words
from liveloop.cube_axis import GridTable
from liveloop.model import BT2020
from liveloop.stock_path import StockPath
from liveloop.table import Front
from scipy.optimize import least_squares

from .common import CONDITION, DARK, Run, as_held, controls, summary

PEAK = 850.0
GAIN = 1.8
AT = np.log([0.3, 1, 3, 8, 20, 45, 100, 220, 450, 800, 1500])  # cd/m2 of the strongest channel


def backlight(q, codes) -> np.ndarray:
    """The factor on the steady light."""
    nits = np.maximum(pq_nits(np.atleast_2d(codes)), 1e-6)
    top = nits.max(axis=1)
    return np.exp(np.interp(np.log(top), AT, q[: len(AT)]) + ((nits / top[:, None]) ** 0.45 - 1) @ q[len(AT) :])


@dataclass(frozen=True)
class ZonedFront(Front):
    """`seen` and `target` are in the light of a steady backlight, so the wanted light is divided by the backlight's factor."""

    q: np.ndarray | None = None

    def target(self, codes, peak: float) -> np.ndarray:
        rgb = pq_nits(np.atleast_2d(codes))
        rgb = rgb * np.minimum(peak / np.maximum(rgb.max(axis=1), 1e-9), 1)[:, None]
        return self.model.nearest(rgb @ BT2020.T / backlight(self.q, codes)[:, None])


def steady(model: StockPath, run: Run) -> np.ndarray:
    return model.show(run.sent, controls(model, run.gain), CONDITION)


def fit_backlight(model: StockPath, runs: list[Run]) -> tuple[np.ndarray, float]:
    """(the parameters of `backlight`, what is left: root mean square of the log of the light)."""
    asked, light = np.concatenate([r.asked for r in runs]), np.concatenate([r.XYZ[:, 1] for r in runs])
    without = np.concatenate([steady(model, r)[:, 1] for r in runs])
    wanted = np.log(np.maximum(light, 0.02) / without)

    def miss(q):
        return np.r_[wanted - np.log(backlight(q, asked)), 0.05 * np.diff(q[: len(AT)], 2), 0.02 * q[len(AT) :]]

    q = least_squares(miss, np.zeros(len(AT) + 3), loss="soft_l1", f_scale=0.05).x
    return q, float(np.sqrt(((wanted - np.log(backlight(q, asked))) ** 2).mean()))


def front_of(runs: list[Run]) -> tuple[ZonedFront, float]:
    """Every run serves the fit of the backlight; only those with this mode's matrix correct the model."""
    model = StockPath.load()
    q, left = fit_backlight(model, runs)
    own = [r for r in runs if r.gain == GAIN]
    # In one array for all runs: the solver behind the table turns even a rounding difference here into a slightly other table.
    asked, light = np.concatenate([r.asked for r in runs]), np.concatenate([r.XYZ for r in runs])
    without = np.concatenate([steady(model, r) for r in runs])
    miss = itp(np.maximum(light, 0.02) / backlight(q, asked)[:, None]) - itp(without)
    keep = np.concatenate([np.full(len(r.asked), r.gain == GAIN) for r in runs])
    return ZonedFront(model, controls(model, GAIN), CONDITION, np.concatenate([r.sent for r in own]), miss[keep], q), left


def build(runs: list[Run], stock: Words) -> tuple[GridTable, int, ZonedFront]:
    """(the table as the monitor would hold it, points held back by the monitor's rule, what it was built on)."""
    front, _ = front_of(runs)
    table, held = as_held(cube_axis.build(front, PEAK), stock)
    return table, held, front


def score(asked, XYZ, labels: list[str], runs: list[Run]) -> dict:
    """Against the light each signal stands for. `runs` give the backlight, which decides what the panel can show."""
    front, _ = front_of(runs)
    want = pq_nits(asked) @ BT2020.T
    grey, dark = np.ptp(asked, axis=1) < 1e-9, want.max(axis=1) < DARK
    inside = front.model.reach(want / backlight(front.q, asked)[:, None])
    return summary(XYZ, want, {"greys": grey & ~dark, "colours": ~grey & ~dark & inside, "dark": dark & (inside | grey),
                               "outside the panel": ~grey & ~inside})
