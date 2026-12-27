"""What both tables share: the recorded readings, the patches of a measured run, the scores, and the monitor's grid."""

import json
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from liveloop import cube, fake
from liveloop import patches as sets
from liveloop.cube_axis import GridTable
from liveloop.link import SWITCHES
from liveloop.model import delta_e_itp
from liveloop.solve import open_controls
from liveloop.stock_path import Condition, StockPath

READINGS = Path(__file__).with_name("readings")
SCALE = sets.HOST_SCALE
SATURATION = 1.3
STRENGTH = 35  # stock's colour strength, held low so that saturated colours do not clip ahead of the table
MASK = SWITCHES["six"] | SWITCHES["strength"]
CONDITION = Condition(STRENGTH)
NEAR_BLACK = 9  # patches at the start of a run that are shown and not scored
DARK = 4.5  # cd/m2: below this the monitor's own black decides the error
HIGHLIGHTS = {"white": (1, 1, 1), "blue sky": (0.45, 0.7, 1), "skin": (1, 0.72, 0.55), "orange": (1, 0.5, 0.12), "yellow-green": (0.7, 1, 0.2)}


@dataclass(frozen=True)
class Run:
    """Readings through one table. `asked`: the signal of the patch. `sent`: the signal that would have looked the same without
    the table, which is what the model of the path behind it has to explain."""

    name: str
    asked: np.ndarray
    sent: np.ndarray
    XYZ: np.ndarray
    gain: float  # of the matrix behind the table

    @classmethod
    def of(cls, data: dict) -> "Run":
        rows = np.array(data["rows"], dtype=float)
        return cls(data["name"], rows[:, :3], rows[:, 3:6], rows[:, 6:], data["gain"])

    def data(self) -> dict:
        return {"name": self.name, "gain": self.gain, "rows": np.hstack([self.asked, self.sent, self.XYZ]).tolist()}


def recorded(mode: str) -> tuple[list[Run], list[dict]]:
    """(the runs the published table was built from, the readings that checked it)."""
    data = json.loads((READINGS / f"{mode}.json").read_text())
    return [Run.of(r) for r in data["runs"]], data["check"]


def scored(check: list[dict]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """(signals, XYZ, labels) of the readings of a run that count."""
    rows = check[NEAR_BLACK:]
    return np.array([r["asked"] for r in rows]), np.array([r["XYZ"] for r in rows]), [r["label"] for r in rows]


def identity(app: Path) -> tuple[cube.Words, bool]:
    """(stock's table, whether it is the real one). Without the application the grid is the same but the order of the
    entries in the monitor's memory is not known, so no file for the monitor can be written."""
    if app.exists():
        return cube.calblock.identity(app), True
    return fake.made_up_identity(), False


def as_held(table: GridTable, stock: cube.Words) -> tuple[GridTable, int]:
    """The table as the monitor would hold it, and how many points its rule held back."""
    words, held = table.words(stock)
    return GridTable.of(words, stock), held


def controls(model: StockPath, gain: float):
    """Matrix, curve and final tables behind the 3D table: only the matrix does something."""
    return open_controls(model, SATURATION, gain)


def run_patches(mode: str, seed: int) -> tuple[list[sets.Patch], list[sets.Patch]]:
    """(black and near-black greys: NEAR_BLACK of them; everything that is scored) of one run: new colours for every seed."""
    dark, bright = np.random.default_rng(seed + 50), np.random.default_rng(seed + 7)

    def low(i):
        mix = dark.uniform(0.08, 1, 3)
        return sets.patch(f"low{i}", tuple(mix / mix.max()), float(np.exp(dark.uniform(np.log(0.5), np.log(DARK)))), SCALE)

    near = [sets.setup(SCALE)[0], *(sets.patch(f"grey{v}", (1, 1, 1), v, SCALE) for v in (0.05, 0.1, 0.2, 0.4, 0.7, 1, 2, 4))]
    scored = sets.fresh_check(SCALE, seed) + [low(i) for i in range(24)]
    if mode == "reference":
        return near, scored + [sets.patch(f"highlight {name} {v}", mix, v, SCALE) for name, mix in HIGHLIGHTS.items() for v in (600, 1000)]
    scored += [sets.patch(f"grey{v}", (1, 1, 1), v, SCALE) for v in (450, 620, 820)]
    scored += [sets.patch(f"bright{i}", tuple(x / x.max()), float(bright.uniform(330, 800)), SCALE)
               for i, x in enumerate(bright.uniform(0.1, 1, (7, 3)))]
    return ([replace(p, window=25) for p in part] for part in (near, scored))


def summary(XYZ, aim, groups: dict[str, np.ndarray]) -> dict[str, tuple[int, float, float]]:
    """{group: (patches, average delta E ITP, worst)}."""
    e = delta_e_itp(np.maximum(XYZ, 1e-3), aim)
    return {name: (int(g.sum()), float(e[g].mean()), float(e[g].max())) for name, g in groups.items() if g.any()}


def text(scores: dict) -> str:
    return "\n".join(f"  {name:18} {n:3} patches   average {mean:5.2f}   worst {worst:4.1f}" for name, (n, mean, worst) in scores.items())
