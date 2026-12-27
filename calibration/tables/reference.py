"""The 3D table of the Reference mode: a steady backlight at full, 330 cd/m2.

1. The stored model of the monitor (liveloop/stock_path.py) predicts the light of every signal.
2. The readings say where the model is wrong. That miss is spread to the signals nearby.
3. A first table puts at each grid point the signal that model and readings expect to look right (`cube_axis.build`).
4. A second pass moves the grid points so that what the monitor makes *between* them is right too, over 17,500 colours,
   many of them dark. The lowest brightness plane never moves: tables that moved it made black glow."""

from dataclasses import dataclass, replace

import numpy as np
from liveloop import cube_axis
from liveloop import patches as sets
from liveloop.colour import itp, pq_code, pq_nits
from liveloop.controls import POINTS, Controls
from liveloop.cube import Words
from liveloop.cube_axis import FREE, GridTable
from liveloop.model import BT2020
from liveloop.stock_path import StockPath
from liveloop.table import Front
from scipy.sparse import block_diag, bmat, csr_matrix, identity, vstack
from scipy.sparse.linalg import lsqr

from .common import CONDITION, DARK, SCALE, Run, as_held, controls, summary

PEAK = 330.0
GAIN = 1.35


@dataclass(frozen=True)
class ReferenceFront(Front):
    def residual(self, codes) -> np.ndarray:
        """Near black a reading speaks only for its close neighbours: 0.012 wide in PQ signal at black, 0.05 from 5 cd/m2 up."""
        if self.at is None:
            return np.zeros((len(codes), 3))
        codes = np.asarray(codes)
        top = np.clip(codes.max(axis=1) / 0.28, 0, 1)
        width = 0.012 + 0.038 * top
        weight = np.exp(-((codes[:, None] - self.at[None]) ** 2).sum(axis=2) / (2 * width[:, None] ** 2))
        return weight @ self.miss / (weight.sum(axis=1)[:, None] + 0.02 + 0.13 * top[:, None])


def front_of(runs: list[Run]) -> ReferenceFront:
    model = StockPath.load()
    held = controls(model, GAIN)
    behind = Controls(held.matrix, POINTS.copy(), held.tables)
    miss = [itp(np.maximum(r.XYZ, 1e-3)) - itp(model.show(r.sent, behind, CONDITION)) for r in runs]
    return ReferenceFront(model, held, CONDITION, np.concatenate([r.sent for r in runs]), np.concatenate(miss))


def dark_colours(count: int = 3000) -> np.ndarray:
    """Signals of colours and greys from 0.4 to 6 cd/m2."""
    rng, out = np.random.default_rng(99), []
    for i in range(count):
        mix = rng.uniform(0, 1, 3) ** rng.choice([1.0, 2.2])
        if i % 5 == 0:
            mix[:] = 1
        out.append(sets.patch("", tuple(mix / mix.max()), float(np.exp(rng.uniform(np.log(0.4), np.log(6)))), SCALE).wire)
    return np.array(out)


def near_black(count: int = 2500) -> np.ndarray:
    """Signals from 0.01 to 0.5 cd/m2."""
    rng, out = np.random.default_rng(5), []
    for i in range(count):
        mix = rng.uniform(0, 1, 3)
        if i % 3 == 0:
            mix[:] = 1
        out.append(sets.patch("", tuple(mix / mix.max()), float(np.exp(rng.uniform(np.log(0.01), np.log(0.5)))), SCALE).wire)
    return np.array(out)


def refit(front: Front, table: GridTable, codes: np.ndarray, rounds: int = 4, smooth: float = 0.2, stay: float = 0.01) -> GridTable:
    """Gauss-Newton on the delta E that the interpolated table really gives, its three columns together."""
    want = itp(front.target(codes, PEAK))
    here = cube_axis.forward(pq_nits(codes))
    weights, bend = cube_axis.weights(here) @ FREE, cube_axis._smooth() @ FREE
    count, points = weights.shape
    prior = vstack([block_diag([bend * smooth] * 3), identity(3 * points) * stay]).tocsr()

    def show(ycc):
        return front.seen(np.clip(pq_code(cube_axis.inverse(ycc)), 0, 1))

    offsets, best = table.offsets.copy(), (np.inf, table.offsets)
    for _ in range(rounds + 1):
        out = here + weights @ offsets
        miss = show(out) - want
        error = np.linalg.norm(miss, axis=1)
        cost = np.minimum(error, 15).mean()
        if cost < best[0]:
            best = (cost, offsets.copy())
        slope = np.stack([(show(out + 1e-4 * axis) - show(out - 1e-4 * axis)) / 2e-4 for axis in np.eye(3)], axis=2)
        trust = (1 / np.sqrt(1 + (error / 4) ** 2)) / 100

        def part(i, c):
            values = trust * np.clip(slope[:, i, c], -6000, 6000)
            return csr_matrix((values, (np.arange(count), np.arange(count))), (count, count)) @ weights

        system = bmat([[part(i, c) for c in range(3)] for i in range(3)]).tocsr()
        right = np.concatenate([-(trust * miss[:, i]) for i in range(3)])
        step = lsqr(vstack([system, prior]).tocsr(), np.r_[right, -(prior @ offsets.T.ravel())], iter_lim=400, damp=0.02)[0]
        offsets = offsets + np.clip(step.reshape(3, points).T, -0.05, 0.05)
    return GridTable(best[1])


def build(runs: list[Run], stock: Words) -> tuple[GridTable, int, ReferenceFront]:
    """(the table as the monitor would hold it, points held back by the monitor's rule, what it was built on)."""
    front = front_of(runs)
    first, _ = as_held(cube_axis.build(front, PEAK), stock)
    codes = np.concatenate([cube_axis.samples(12000, PEAK), dark_colours(), near_black()])
    second, _ = as_held(refit(front, first, codes), stock)
    table, held = as_held(replace(second, offsets=FREE @ second.offsets), stock)
    return table, held, front


def score(asked, XYZ, labels: list[str]) -> dict:
    """Against the light each signal stands for; highlights against the same hue at 330 cd/m2."""
    model, wire = StockPath.load(), pq_nits(asked)
    want = wire @ BT2020.T
    high = np.array([label.startswith("highlight") for label in labels])
    aim = want.copy()
    aim[high] = model.nearest((wire * np.minimum(PEAK / np.maximum(wire.max(axis=1), 1e-9), 1)[:, None])[high] @ BT2020.T)
    grey, dark, inside = np.ptp(asked, axis=1) < 1e-9, want.max(axis=1) < DARK, model.reach(want)
    return summary(XYZ, aim, {"greys": grey & ~dark & ~high, "colours": ~grey & ~dark & inside & ~high, "dark": dark & inside,
                              "highlights": high, "outside the panel": ~inside & ~high})
