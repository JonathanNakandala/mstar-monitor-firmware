"""Matrix, PQ curve and final tables that bring the model (stock_path.py) closest to what the signal stands for.

The tables are written as changes to a `base`: the matrix, a gain along the curve and a light change along each table,
pulled towards no change. `shift` is what the readings say the model gets wrong, so that with `base` = the tables that
were measured the model only gives the change."""

import numpy as np

from .colour import itp, pq_code, pq_nits
from .controls import INDEX, POINTS, Controls
from .lsq import least_squares
from .model import BT2020
from .patches import DARK
from .stock_path import GAMMA, TINT_AT, Condition, StockPath, decoded

LUMA = np.array([0.2627, 0.678, 0.0593])  # BT.2020
CURVE_AT = np.log([0.5, 1, 2, 3, 5, 8, 12, 20, 30, 45, 70, 100, 140, 185, 240, 300, 360])  # cd/m2 where the curve's gain is set
_C, _T = len(CURVE_AT), len(TINT_AT)
EDGE_WEIGHT = 1.0  # of a colour outside what the panel can show, against one inside
LIMIT = 4095 / 1024  # of a matrix entry in the block
CURVE_SMOOTH = 0.7
CURVE_HOLD = 2.0
DARK_SHARE = 0.2  # of a grey's weight below 4.5 cd/m2
NEAR = 3.6  # where an entry starts to cost: the curve has to carry the rest


def open_controls(model: StockPath, saturation: float = 1.0, gain: float = 1.35) -> Controls:
    """A plain start: the matrix that makes the model's primaries BT.2020, its largest row sum `gain`, saturation around
    the luma by `saturation`; curve and tables that change nothing."""
    matrix = np.linalg.solve(model.panel_primaries(), BT2020)
    matrix = matrix / matrix.sum(axis=1).max() * gain
    matrix = matrix @ ((1 - saturation) * np.outer(np.ones(3), LUMA) + saturation * np.eye(3))
    return Controls(matrix, POINTS.copy(), np.tile(INDEX, (3, 1))).rounded()


def controls_of(q, base: Controls, cap: float) -> Controls:
    """`q`: 9 for the matrix, log curve gain at CURVE_AT, log light change of each table at TINT_AT. The curve ends at
    `cap` cd/m2."""
    nits = np.minimum(pq_nits(POINTS), cap)
    gain = np.interp(np.log(np.maximum(nits, 1e-3)), CURVE_AT, q[9 : 9 + _C])
    before = decoded(np.minimum(POINTS, pq_code(cap))[:, None], base)[:, 0]
    curve = np.maximum.accumulate(pq_code(np.minimum(before * np.exp(gain), 9000)))
    light = np.log(np.maximum(INDEX, 1e-4)) * GAMMA
    tables = []
    for c in range(3):
        change = q[9 + _C + _T * c : 9 + _C + _T * (c + 1)]
        table = base.tables[c] * np.exp(np.interp(light, TINT_AT, change) / GAMMA)
        table[0] = 0
        tables.append(np.maximum.accumulate(np.clip(table, 0, 1)))
    matrix = np.clip(base.matrix + q[:9].reshape(3, 3) * 2, -LIMIT, LIMIT)
    return Controls(matrix, curve, np.array(tables))


def choose(model: StockPath, base: Controls, codes, wanted, condition: Condition, *, shift=None, grey_weight: float = 12.0,
           hold: float = 1.0, peak: float = 330, steps: int = 40, edge_weight: float = EDGE_WEIGHT) -> tuple[Controls, np.ndarray]:
    """(tables, the delta E ITP expected for each of `codes`). A colour the panel cannot show is aimed at the nearest one it
    can, with `edge_weight` against 1 for a colour it can show; its delta E is to that nearest one."""
    codes, wanted = np.asarray(codes, dtype=float), np.asarray(wanted, dtype=float)
    add = np.zeros_like(wanted) if shift is None else np.asarray(shift)
    want, grey = itp(model.nearest(wanted)), np.ptp(codes, axis=1) < 1e-9
    weight = np.where(model.reach(wanted), 1.0, edge_weight)
    if grey_weight > 0:
        weight = weight * np.where(grey, grey_weight * np.where(pq_nits(codes).max(axis=1) < DARK, DARK_SHARE, 1.0), 1.0)
    weight = weight[:, None] ** 0.5
    cap = 1.1 * peak

    def predicted(controls):
        return itp(model.show(codes, controls, condition)) + add

    def miss(q):
        out = (predicted(controls_of(q, base, cap)) - want) * weight
        over = 100 * np.maximum(np.abs(base.matrix.ravel() + 2 * q[:9]) - NEAR, 0)
        curve, tables = q[9 : 9 + _C], q[9 + _C :]
        return np.concatenate([out.ravel(), over, hold * 3 * q[:9], hold * CURVE_HOLD * curve, CURVE_SMOOTH * np.diff(curve, 2), hold * 8 * tables,
                               10 * np.diff(tables.reshape(3, _T), axis=1).ravel()])

    controls = controls_of(least_squares(miss, np.zeros(9 + _C + 3 * _T), steps), base, cap).rounded()
    return controls, np.linalg.norm(predicted(controls) - want, axis=1)


def around(codes, at, shift) -> np.ndarray:
    """What the readings' misses `shift` at the signals `at` mean for other signals `codes`: a weighted mean of the near
    ones, going to nothing where none is near."""
    distance = ((np.asarray(codes)[:, None] - np.asarray(at)[None]) ** 2).sum(axis=2)
    weight = np.exp(-distance / 0.004) + 1e-9
    return (weight @ shift) / (weight.sum(axis=1)[:, None] + 0.05)
