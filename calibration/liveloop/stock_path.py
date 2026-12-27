"""The model of the monitor's HDR path on the live build, its fitter, and the stored parameters.

The order of the stages is INFERRED from readings, not read from registers:

    decoded input after our curve (cd/m2)
      -> 1/2.2 coding
      -> stock's tone curve, looked up on the BT.601 luma of the coded channels; the three channels scale alike
      -> (the 3D table: `cube_axis.py`)
      -> split on BT.601 luma: brightness through a line G (with or without stock's brightness curve),
         colour differences times k, k in proportion to the colour strength
      -> back to light -> OUR MATRIX -> 1/2.2 -> our final tables
      -> a small tint per channel -> three panel primaries, on top of black

`fit` moves the parameters to readings. What it starts from and is pulled towards is `centre`: zero for the stored model
itself (stock_fit.py), the stored model for a session, so that what was not measured stays as known."""

import json
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares as bounded

from .colour import itp, pq_nits
from .controls import INDEX, POINTS, Controls
from .lsq import least_squares
from .model import delta_e_itp

STORED = Path(__file__).with_name("stock_path.json")
LUMA_SPLIT = np.array([0.299, 0.587, 0.114])  # BT.601: tone curve, 3D table and brightness/colour split
GAMMA = 2.2
DARK = 1e-6
TONE_AT = np.log([0.15, 0.5, 1.5, 4, 10, 25, 60, 120, 220, 380, 650, 1100])  # cd/m2 into the tone curve
# Start values of the tone curve: what comes out, as a share of full, at TONE_AT.
TONE_START = np.log([0.0022, 0.0038, 0.0072, 0.0135, 0.0263, 0.0605, 0.125, 0.195, 0.28, 0.38, 0.57, 0.8])
LINE_AT = np.array([0, 0.03, 0.08, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 1.0, 1.3])  # coded brightness
TINT_AT = np.log([0.002, 0.01, 0.04, 0.12, 0.35, 1.0])  # share of full light of a panel channel
# Start of the primaries (columns XYZ, cd/m2 above black): near what the panel was found to be, 330 cd/m2 white.
PRIMARIES_START = np.array([[161.0, 84.0, 52.0], [76.0, 246.0, 19.0], [0.2, 23.0, 282.0]])

_N, _L = len(TONE_AT), len(LINE_AT)
MATRIX = slice(0, 9)  # change of the primaries, as shares of each column's largest
TONE = slice(9, 9 + _N)
LINE_ON = slice(TONE.stop, TONE.stop + _L)
LINE_OFF = slice(LINE_ON.stop, LINE_ON.stop + _L)
GAIN = LINE_OFF.stop  # log of the colour gain k at strength 50
TINT = slice(GAIN + 1, GAIN + 1 + 3 * len(TINT_AT))
PARAMETERS = TINT.stop


@dataclass(frozen=True)
class Condition:
    """The switches in force: the colour strength (50: no change) and whether stock's brightness curve is off."""

    strength: int = 50
    curve_off: bool = False


@dataclass(frozen=True)
class Group:
    """Readings taken with one set of tables and switches."""

    codes: np.ndarray  # (n, 3) PQ signal that reached the monitor
    controls: Controls
    XYZ: np.ndarray  # (n, 3)
    condition: Condition
    weight: float = 1.0


@dataclass(frozen=True)
class StockPath:
    black: np.ndarray
    primaries: np.ndarray  # columns: XYZ above black at full drive, before the `MATRIX` change
    p: np.ndarray

    def panel_primaries(self) -> np.ndarray:
        return self.primaries + self.p[MATRIX].reshape(3, 3) * np.abs(self.primaries).max(axis=0)

    def tone(self, nits) -> np.ndarray:
        """Stock's tone curve: cd/m2 to the share of full; a straight line below the first point."""
        x = np.log(np.maximum(nits, DARK))
        return np.exp(np.interp(x, TONE_AT, TONE_START + self.p[TONE]) + np.minimum(x - TONE_AT[0], 0))

    def line(self, y, curve_off: bool = False) -> np.ndarray:
        return y * np.exp(np.interp(y, LINE_AT, self.p[LINE_OFF if curve_off else LINE_ON]))

    def gain(self, strength: int = 50) -> float:
        return float(np.exp(self.p[GAIN])) * strength / 50

    def stock(self, nits, condition: Condition) -> np.ndarray:
        """What stock's stages make of the decoded input: the light our matrix gets."""
        code = np.maximum(nits, 0) ** (1 / GAMMA)
        y = (code @ LUMA_SPLIT) ** GAMMA  # the grey that has the same coded luma
        coded = code * ((self.tone(y) / np.maximum(y, DARK)) ** (1 / GAMMA))[:, None]
        luma = coded @ LUMA_SPLIT
        out = self.line(luma, condition.curve_off)[:, None] + self.gain(condition.strength) * (coded - luma[:, None])
        return np.clip(out, 0, None) ** GAMMA

    def panel(self, stock, controls: Controls) -> np.ndarray:
        x = np.clip(stock @ controls.matrix.T, 0, 1) ** (1 / GAMMA)
        drive = np.stack([np.interp(x[:, c], INDEX, controls.tables[c]) for c in range(3)], 1)
        light = np.log(np.maximum(drive, DARK)) * GAMMA
        tint = self.p[TINT].reshape(3, -1)
        light = light + np.stack([np.interp(light[:, c], TINT_AT, tint[c]) for c in range(3)], 1)
        return self.black + np.exp(light) @ self.panel_primaries().T

    def show(self, codes, controls: Controls, condition: Condition = Condition(), nits=None) -> np.ndarray:
        """XYZ for PQ signals (n, 3). `nits`: `decoded(codes, controls)`, if the caller has it already."""
        nits = decoded(codes, controls) if nits is None else nits
        return self.panel(self.stock(nits, condition), controls)

    def amounts(self, xyz) -> np.ndarray:
        return np.linalg.solve(self.panel_primaries(), (np.atleast_2d(xyz) - self.black).T).T

    def reach(self, xyz, below: float = 0.004, above: float = 1.0) -> np.ndarray:
        """Which colours the panel can show: hardly any negative light, and no channel above full."""
        a = self.amounts(xyz)
        return (a.min(axis=1) >= -below * a.max(axis=1)) & (a.max(axis=1) <= above)

    def nearest(self, xyz) -> np.ndarray:
        """`xyz`, or for a colour the panel cannot show the closest one it can, by delta E ITP."""
        xyz = np.atleast_2d(np.asarray(xyz, dtype=float))
        out, columns = xyz.copy(), self.panel_primaries().T
        for i in np.flatnonzero(~self.reach(xyz)):
            want = itp(xyz[i : i + 1])[0]
            start = np.clip(self.amounts(xyz[i])[0], 1e-4, 0.999) ** 0.5  # the root, so that dark amounts move too
            root = bounded(lambda q: itp((self.black + q**2 @ columns)[None])[0] - want, start, bounds=(0, 1)).x
            out[i] = self.black + root**2 @ columns
        return out

    def with_black(self, black) -> "StockPath":
        return replace(self, black=np.asarray(black, dtype=float))

    def save(self, path: Path, about: str) -> None:
        path.write_text(json.dumps({"about": about, "black": np.round(self.black, 5).tolist(),
                                    "primaries": np.round(self.primaries, 5).tolist(),
                                    "p": np.round(self.p, 6).tolist()}, indent=1) + "\n")

    @classmethod
    def load(cls, path: Path = STORED) -> "StockPath":
        data = json.loads(path.read_text())
        p = np.array(data["p"], dtype=float)
        if len(p) != PARAMETERS:
            raise ValueError(f"{path}: {len(p)} parameters, the model has {PARAMETERS}")
        return cls(np.array(data["black"], dtype=float), np.array(data["primaries"], dtype=float), p)


def decoded(codes, controls: Controls) -> np.ndarray:
    """cd/m2 the PQ decoder is given (as `Controls.decoded`, on whole arrays)."""
    return pq_nits(np.interp(np.atleast_2d(codes), POINTS, controls.curve))


def _priors(d: np.ndarray) -> list[np.ndarray]:
    """How far the parameters are from the centre, and how uneven that difference is."""
    return [8 * d[MATRIX], 0.5 * d[TONE], 3 * np.diff(d[TONE], 2), 2 * d[LINE_ON.start : LINE_OFF.stop],
            4 * np.diff(d[LINE_ON], 2), 4 * np.diff(d[LINE_OFF], 2), d[GAIN : GAIN + 1], 8 * d[TINT]]


def fit(groups: list[Group], start: StockPath, centre: np.ndarray | None = None, steps: int = 60) -> StockPath:
    """`start` moved to the readings of `groups`. `centre`: what the priors hold on to (default: `start`'s own)."""
    centre = start.p if centre is None else centre
    ready = [(g, decoded(g.codes, g.controls), itp(g.XYZ)) for g in groups]

    def miss(p):
        model = replace(start, p=p)
        out = [g.weight * (itp(model.show(g.codes, g.controls, g.condition, nits)) - seen).ravel() for g, nits, seen in ready]
        return np.concatenate(out + _priors(p - centre))

    return replace(start, p=least_squares(miss, start.p, steps))


def errors(model: StockPath, group: Group) -> np.ndarray:
    """delta E ITP of the model on readings."""
    return delta_e_itp(np.maximum(model.show(group.codes, group.controls, group.condition), 1e-4), group.XYZ)
