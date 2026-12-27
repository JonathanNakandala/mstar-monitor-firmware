"""Where a colour lies in the monitor's 3D table, and a table that puts the right colour at each place.

Measured with tables that dip at single grid planes (docs/dell-up2718q/colour-table.md): the light is coded by 1/2.2, the
three channels are scaled alike so that their BT.601 luma follows AXIS, and the table is addressed with the BT.601 Y Cb Cr of that.
AXIS is a fit. How the monitor interpolates is not known; trilinear here."""

from dataclasses import dataclass
from itertools import product

import numpy as np
from scipy.sparse import csr_matrix, diags, vstack
from scipy.sparse.linalg import lsqr

from . import cube
from . import patches as sets
from .colour import itp, pq_code, pq_nits
from .stock_path import GAMMA, LUMA_SPLIT
from .table import TOP_CODE, Front

# Coded luma at the table for a grey of PQ signal AXIS_AT. The 0.075 is from 20 dark patches read
# through dips at planes 1 to 3.
AXIS_AT = np.array([0, 0.1, 0.18, 0.26, 0.34, 0.42, 0.52, 0.62, 0.72, 0.82, 1.0])
AXIS = np.array([0, 0.075, 0.139, 0.215, 0.287, 0.374, 0.479, 0.582, 0.690, 0.799, 0.908])
SPANS = np.array(cube.lut3d.SPANS, dtype=float)
CENTRE = np.array([cube.lut3d.FLOOR, 0x8000, 0x8000], dtype=float)
KR, _, KB = LUMA_SPLIT
TO_YCC = np.array([LUMA_SPLIT, (np.array([0, 0, 1]) - LUMA_SPLIT) / (2 - 2 * KB), (np.array([1, 0, 0]) - LUMA_SPLIT) / (2 - 2 * KR)])
TO_RGB = np.linalg.inv(TO_YCC)
SIZE = 17
# The lowest brightness plane stays exactly as stock has it: tables fitted without this lifted black from 0.37 to 2.7 cd/m2.
FREE = diags((np.arange(SIZE**3) >= SIZE * SIZE).astype(float)).tocsr()


def forward(nits) -> np.ndarray:
    """Y Cb Cr (0..1, -0.5..0.5) at the table, for light (n, 3) behind the PQ decoder."""
    code = np.maximum(nits, 1e-7) ** (1 / GAMMA)
    luma = code @ LUMA_SPLIT
    return code * (np.interp(pq_code(luma**GAMMA), AXIS_AT, AXIS) / luma)[:, None] @ TO_YCC.T


def inverse(ycc) -> np.ndarray:
    """The light that would arrive at the table as `ycc`."""
    code = np.maximum(np.atleast_2d(ycc) @ TO_RGB.T, 1e-6)
    luma = code @ LUMA_SPLIT
    grey = pq_nits(np.interp(luma, AXIS, AXIS_AT))
    return (code / luma[:, None]) ** GAMMA * grey[:, None]


def weights(ycc) -> csr_matrix:
    """(n, 17**3): the share of each grid point."""
    at = np.clip(ycc * [16, 16, 16] + [0, 8, 8], 0, 16)
    low = np.minimum(at.astype(int), 15)
    part, rows, columns, values = at - low, [], [], []
    for corner in product((0, 1), repeat=3):
        rows.append(np.arange(len(at)))
        columns.append((low + corner) @ [SIZE * SIZE, SIZE, 1])
        values.append(np.prod(np.where(corner, part, 1 - part), axis=1))
    return csr_matrix((np.concatenate(values), (np.concatenate(rows), np.concatenate(columns))), (len(at), SIZE**3))


def _smooth() -> csr_matrix:
    """Second differences along the three axes: carries a table on to points no colour reaches."""
    index = np.arange(SIZE**3).reshape((SIZE,) * 3)
    lines = []
    for axis in range(3):
        a = np.moveaxis(index, axis, 0)
        lines.append(np.stack([a[:-2].ravel(), a[1:-1].ravel(), a[2:].ravel()], axis=1))
    every = np.concatenate(lines)
    n = len(every)
    return csr_matrix((np.tile([1.0, -2.0, 1.0], n), (np.repeat(np.arange(n), 3), every.ravel())), (n, SIZE**3))


@dataclass(frozen=True)
class GridTable:
    offsets: np.ndarray  # (17**3, 3) in Y Cb Cr

    def apply(self, codes) -> np.ndarray:
        """The signals that without a table would arrive as these do with it."""
        ycc = forward(pq_nits(np.atleast_2d(codes)))
        return pq_code(inverse(ycc + weights(ycc) @ self.offsets))

    def words(self, stock: cube.Words) -> tuple[cube.Words, int]:
        """(the table's words, how many points had to be held back for the monitor's rule)."""
        steps, out, held = np.rint(self.offsets * SPANS).astype(int), [], 0
        for old in stock:
            if not old[0]:
                out.append((0, 0, 0))
                continue
            y, cb, cr = cube.calblock.grid(old)
            step = steps[(y * SIZE + cb) * SIZE + cr]
            new = tuple(int(min(max(o + s, 0), 0xFFFF)) for o, s in zip(old, step, strict=True))
            if not cube.point_good(new, old):
                held += 1
                step = np.clip(step, -cube.LIMIT, cube.LIMIT)
                new = tuple(int(min(max(o + s, 0), 0xFFFF)) for o, s in zip(old, step, strict=True))
            out.append(new)
        return cube.check(out, stock), held

    @classmethod
    def of(cls, words: cube.Words, stock: cube.Words) -> "GridTable":
        """What the monitor holds, rounding and holding back included."""
        offsets = np.zeros((SIZE**3, 3))
        for new, old in zip(words, stock, strict=True):
            if old[0]:
                y, cb, cr = cube.calblock.grid(old)
                offsets[(y * SIZE + cb) * SIZE + cr] = (np.array(new) - old) / SPANS
        return cls(offsets)


def samples(count: int, peak: float, seed: int = 1234) -> np.ndarray:
    """Signals to fit over: P3 colours and greys from 0.01 to 2,000 cd/m2, more of them below the peak, and BT.2020's edge."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(count):
        mix = rng.uniform(0, 1, 3) ** rng.choice([1.0, 2.2])
        if i % 4 == 1:
            mix[rng.integers(3)] = 0
        if i % 8 == 0:
            mix[:] = 1
        mix /= mix.max()
        top = 2000 if i % 5 == 0 else peak * 1.1
        nits = float(np.exp(rng.uniform(np.log(0.01 if i % 6 == 2 else 0.3), np.log(0.5 if i % 6 == 2 else top))))
        out.append(sets.pure("", mix, nits / sets.HOST_SCALE, sets.HOST_SCALE).wire if i % 10 == 3
                   else sets.patch("", tuple(map(float, mix)), nits, sets.HOST_SCALE).wire)
    return np.array(out)


def build(front: Front, peak: float, count: int = 12000, smooth: float = 0.6, stay: float = 0.02) -> GridTable:
    """Offsets by which the interpolated signals come closest to the inputs that look right, weighed by what a step there does
    to the picture; smooth where nothing is asked."""
    codes = samples(count, peak)
    want = front.target(codes, peak)
    q = front.invert(want, np.minimum(codes, pq_code(peak)))
    here, there = forward(pq_nits(codes)), forward(pq_nits(q))
    step, slope = 1e-3, []
    for axis in np.eye(3):
        up, down = (front.seen(np.clip(pq_code(inverse(there + s * axis)), 0, TOP_CODE)) for s in (step, -step))
        slope.append(np.linalg.norm(up - down, axis=1) / (2 * step))
    w, bend = weights(here) @ FREE, _smooth() @ FREE
    left = np.linalg.norm(front.seen(q) - itp(want), axis=1)
    offsets = np.zeros((SIZE**3, 3))
    for c in range(3):
        weigh = np.clip(slope[c], 1, 4000) / 100 / (1 + left / 3)
        rows = csr_matrix((weigh, (np.arange(count), np.arange(count))), (count, count)) @ w
        eye = csr_matrix((np.full(SIZE**3, stay), (np.arange(SIZE**3), np.arange(SIZE**3))), (SIZE**3, SIZE**3))
        a = vstack([rows, bend * smooth, eye]).tocsr()
        offsets[:, c] = lsqr(a, np.r_[weigh * (there - here)[:, c], np.zeros(bend.shape[0] + SIZE**3)], iter_lim=600)[0]
    return GridTable(FREE @ offsets)
