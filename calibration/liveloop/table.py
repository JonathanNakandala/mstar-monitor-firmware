"""An input table in front of the whole path: each signal colour is replaced by the one that the model says looks right.

This is not the monitor's own 3D table (`cube_axis.py`): the computer applies it to the patches it sends, to see what a table
could gain. The node count, the coding of the axes and the interpolation are parameters.

Nodes hold PQ signal. `plain` puts in each node the input that gives the node's colour; `fitted` moves the nodes so that
what the interpolation gives between them is closest, over many colours."""

from dataclasses import dataclass
from itertools import product

import numpy as np

from . import patches as sets
from .colour import itp, pq_code, pq_nits
from .controls import Controls
from .model import BT2020
from .stock_path import Condition, StockPath

TOP_CODE = 0.92  # nothing above this is asked of the monitor
AXES = ("pq", "pq-peak", "gamma22")
INTERPOLATIONS = ("trilinear", "tetrahedral")
METHODS = ("plain", "fitted")


def axis_positions(code, axes: str, peak: float) -> np.ndarray:
    """Where a signal value lies on the table's axis, 0..1."""
    if axes == "pq":
        return np.clip(code, 0, 1)
    if axes == "pq-peak":
        return np.clip(code / pq_code(peak), 0, 1)
    if axes == "gamma22":
        return np.clip(pq_nits(code) / peak, 0, 1) ** (1 / 2.2)
    raise ValueError(f"axes: {', '.join(AXES)}")


def node_codes(size: int, axes: str, peak: float) -> np.ndarray:
    """The signal value at each node of an axis."""
    u = np.linspace(0, 1, size)
    if axes == "pq":
        return u
    if axes == "pq-peak":
        return u * pq_code(peak)
    return pq_code(u**2.2 * peak)


def corners(u: np.ndarray, size: int, interpolation: str) -> tuple[np.ndarray, np.ndarray]:
    """(node indices into size**3, weights), a row for each position `u` (n, 3): 8 corners, or the 4 of a tetrahedron."""
    v = np.clip(u, 0, 1) * (size - 1)
    low = np.minimum(v.astype(int), size - 2)
    f = v - low
    stride = np.array([size * size, size, 1])
    base = low @ stride
    if interpolation == "trilinear":
        steps = np.array(list(product((0, 1), repeat=3)))
        weights = np.prod(np.where(steps[None, :, :] == 1, f[:, None, :], 1 - f[:, None, :]), axis=2)
        return base[:, None] + steps @ stride, weights
    if interpolation != "tetrahedral":
        raise ValueError(f"interpolation: {', '.join(INTERPOLATIONS)}")
    order = np.argsort(-f, axis=1, kind="stable")
    g = np.take_along_axis(f, order, axis=1)
    weights = np.stack([1 - g[:, 0], g[:, 0] - g[:, 1], g[:, 1] - g[:, 2], g[:, 2]], axis=1)
    path = np.cumsum(stride[order], axis=1)
    return base[:, None] + np.concatenate([np.zeros((len(u), 1), dtype=int), path], axis=1), weights


@dataclass(frozen=True)
class InputTable:
    nodes: np.ndarray  # (size, size, size, 3) PQ signal
    axes: str
    peak: float  # cd/m2 the signal is limited to
    interpolation: str

    def apply(self, codes) -> np.ndarray:
        size = len(self.nodes)
        index, weights = corners(axis_positions(np.atleast_2d(codes), self.axes, self.peak), size, self.interpolation)
        return np.einsum("nk,nkc->nc", weights, self.nodes.reshape(-1, 3)[index])


@dataclass(frozen=True)
class Front:
    """What stands behind the table: the model, the tables and switches in force, and what readings with exactly these
    found the model to miss."""

    model: StockPath
    controls: Controls
    condition: Condition
    at: np.ndarray | None = None  # signals that were read
    miss: np.ndarray | None = None  # ... and itp(read) - itp(model)

    def residual(self, codes) -> np.ndarray:
        if self.at is None:
            return np.zeros((len(codes), 3))
        distance = ((np.asarray(codes)[:, None] - self.at[None]) ** 2).sum(axis=2)
        weight = np.exp(-distance / (2 * 0.05**2))
        return (weight @ self.miss) / (weight.sum(axis=1)[:, None] + 0.15)

    def seen(self, codes) -> np.ndarray:
        """Scaled ICtCp the monitor is expected to give for signals that reach it."""
        return itp(self.model.show(codes, self.controls, self.condition)) + self.residual(codes)

    def target(self, codes, peak: float) -> np.ndarray:
        """XYZ to aim at for signal colours. The strongest channel is limited to `peak` and the others scaled with it, so that
        a highlight keeps its hue; the monitor's black is part of what is wanted, as in the loop's score; what the panel
        cannot show becomes the nearest colour it can."""
        rgb = pq_nits(np.atleast_2d(codes))
        rgb = rgb * np.minimum(peak / np.maximum(rgb.max(axis=1), 1e-9), 1)[:, None]
        return self.model.nearest(rgb @ BT2020.T)

    def invert(self, want_xyz, start, steps: int = 40) -> np.ndarray:
        """Signals that give `want_xyz` as nearly as the path allows: damped Gauss-Newton, colour by colour."""
        want, q = itp(want_xyz), np.clip(start, 0, TOP_CODE)
        damp = np.full(len(q), 0.1)
        r = self.seen(q) - want
        cost = (r**2).sum(axis=1)
        eye = np.eye(3)
        for _ in range(steps):
            slope = self.slope(q)
            normal = slope.transpose(0, 2, 1) @ slope
            gradient = np.einsum("nki,nk->ni", slope, r)
            scale = np.einsum("nii->ni", normal)[:, :, None] * eye + eye
            step = np.linalg.solve(normal + damp[:, None, None] * scale, gradient[:, :, None])[:, :, 0]
            new = np.clip(q - np.clip(step, -0.08, 0.08), 0, TOP_CODE)
            new_r = self.seen(new) - want
            then = (new_r**2).sum(axis=1)
            better = then < cost
            q[better], r[better], cost[better] = new[better], new_r[better], then[better]
            damp = np.clip(np.where(better, damp / 4, damp * 5), 1e-6, 1e8)
        return q

    def slope(self, q) -> np.ndarray:
        return np.stack([(self.seen(q + 1e-4 * e) - self.seen(q - 1e-4 * e)) / 2e-4 for e in np.eye(3)], axis=2)


def colours(count: int, seed: int, scale: float = sets.HOST_SCALE) -> np.ndarray:
    """Signals of P3 colours and some greys, 1.5 to 330 cd/m2: what the nodes are fitted over."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(count):
        mix = rng.uniform(0, 1, 3)
        if i % 2:
            mix[rng.integers(3)] = 0
        if i % 10 == 0:
            mix[:] = 1
        mix /= mix.max()
        nits = float(np.exp(rng.uniform(np.log(1.5), np.log(330))))
        out.append(sets.patch("", tuple(map(float, mix)), nits, scale).wire)
    return np.array(out)


def fit_nodes(table: InputTable, front: Front, samples: np.ndarray, stay: float = 3e4, rounds: int = 200) -> InputTable:
    """The nodes that make the interpolated signals come out closest to each sample's colour, to first order around the
    input that would be exact. Conjugate gradients on the normal equations; unreached nodes keep their plain value."""
    size = len(table.nodes)
    want = front.target(samples, table.peak)
    exact = front.invert(want, table.apply(samples))
    slope = front.slope(exact)
    left = np.linalg.norm(front.seen(exact) - itp(want), axis=1)
    trust = 1 / (1 + (left / 3) ** 2)  # where no input gives the colour, the nodes should not be bent for it
    normal = trust[:, None, None] * (slope.transpose(0, 2, 1) @ slope)
    index, weights = corners(axis_positions(samples, table.axes, table.peak), size, table.interpolation)

    def spread(per_sample):
        out = np.zeros((size**3, 3))
        np.add.at(out, index, weights[:, :, None] * per_sample[:, None, :])
        return out

    def product_of(v):
        return spread(np.einsum("nij,nj->ni", normal, np.einsum("nk,nkc->nc", weights, v[index]))) + stay * v

    v0 = table.nodes.reshape(-1, 3)
    diagonal = np.zeros((size**3, 3))
    np.add.at(diagonal, index, weights[:, :, None] ** 2 * np.einsum("nii->ni", normal)[:, None, :])
    diagonal += stay
    v = v0.copy()
    r = spread(np.einsum("nij,nj->ni", normal, exact)) + stay * v0 - product_of(v)
    z = r / diagonal
    p, rz = z.copy(), (r * z).sum()
    first = rz
    for _ in range(rounds):
        if rz <= 1e-8 * first:
            break
        ap = product_of(p)
        alpha = rz / (p * ap).sum()
        v += alpha * p
        r -= alpha * ap
        z = r / diagonal
        rz, old = (r * z).sum(), rz
        p = z + rz / old * p
    return InputTable(np.clip(v, 0, TOP_CODE).reshape(table.nodes.shape), table.axes, table.peak, table.interpolation)


def build(front: Front, size: int = 17, axes: str = "gamma22", method: str = "fitted", interpolation: str = "tetrahedral",
          peak: float = 330, samples: int = 8000) -> InputTable:
    if method not in METHODS or size < 2:
        raise ValueError(f"method: {', '.join(METHODS)}; two nodes or more an axis")
    u = node_codes(size, axes, peak)
    at = np.stack(np.meshgrid(u, u, u, indexing="ij"), axis=-1).reshape(-1, 3)
    nodes = front.invert(front.target(at, peak), at.copy()).reshape(size, size, size, 3)
    table = InputTable(nodes, axes, peak, interpolation)
    return fit_nodes(table, front, colours(samples, 1234)) if method == "fitted" else table


def check_patches(model: StockPath, scale: float = sets.HOST_SCALE) -> list[sets.Patch]:
    """Colours no table is fitted to: the loop's unseen and its own, greys between, and 20 more P3 mixes."""
    from .loop import _grey_check

    rng = np.random.default_rng(3)
    more = []
    for i in range(260):
        mix = rng.uniform(0, 1, 3)
        if i % 2:
            mix[rng.integers(3)] = 0
        mix /= mix.max()
        nits = float(np.exp(rng.uniform(np.log(5), np.log(300))))
        more.append(sets.patch(f"q{i}", tuple(map(float, mix)), nits, scale))
    all_of = [*sets.unseen(scale), *_grey_check(scale), *sets.round_set(scale), *more[1:40:2]]
    wanted = np.array([p.wanted for p in all_of])
    ok = model.reach(wanted) & (wanted[:, 1] >= 1.5)
    return [p for p, keep in zip(all_of, ok, strict=True) if keep]


def predict(table: InputTable | None, front: Front, patches: list[sets.Patch]) -> np.ndarray:
    """delta E ITP expected for each patch; without a table: the signal as it is."""
    wire = np.array([p.wire for p in patches])
    sent = wire if table is None else table.apply(wire)
    return np.linalg.norm(front.seen(sent) - itp(np.array([p.wanted for p in patches])), axis=1)
