"""The picture chip's 3D table: 17 x 17 x 17 points, three 16-bit words a point.

A cube is {(i, j, k): (a, b, c)}: the output words at grid point i, j, k (0..16).

Read from the firmware:
  * 8 banks by the parity of (i, j, k), i the highest bit of the bank number. Column 0 is the slowest axis.
  * Order inside a bank: i, then j, then k, except for some points with an index of 16. `cube_from_lattice` takes each
    slot's point from the stock identity table instead.
  * Axis 0 spans 16..235 (x 256), axes 1 and 2 span 16..240.

Found by measuring: the axes are Y, Cb, Cr with the BT.601 weights, and the table comes after stock's tone curve
(docs/dell-up2718q/colour-table.md). `calibration/liveloop/cube_axis.py` holds the finer details. The other encodings stay
here for comparison. Interpolation is taken as linear on each axis.
"""

from itertools import product

FULL = 65280  # the word for 1.0
POINTS = 17
SPANS = (219 * 256, 224 * 256, 224 * 256)
FLOOR = 16 * 256
BANK_DEPTHS = (0x2E0, 0x290, 0x290, 0x240, 0x290, 0x240, 0x240, 0x200)
LUMA = {"ycbcr601": (0.299, 0.114), "ycbcr709": (0.2126, 0.0722), "ycbcr2020": (0.2627, 0.0593)}
ENCODINGS = (*LUMA, "rgb")


def bank_of(point):
    i, j, k = point
    return (i & 1) << 2 | (j & 1) << 1 | (k & 1)


def level(axis, index):
    """The stored word an identity cube holds for grid `index` on `axis`."""
    return min(FLOOR + index * SPANS[axis] // 16, 0xEFFF if axis else 0xEB00)


def identity():
    return {p: tuple(level(a, n) for a, n in enumerate(p)) for p in product(range(POINTS), repeat=3)}


def transformed(cube, function):
    """A cube with `function(words) -> words` applied to every point (identity -> wrong table)."""
    return {point: tuple(function(words)) for point, words in cube.items()}


def to_banks(cube):
    """Eight word-triple lists as the chip's port takes them, lexicographic, zero padded."""
    banks = [[] for _ in BANK_DEPTHS]
    for point in sorted(cube):
        banks[bank_of(point)].append(cube[point])
    return [b + [(0, 0, 0)] * (depth - len(b)) for b, depth in zip(banks, BANK_DEPTHS, strict=True)]


def from_banks(banks):
    out = {}
    for number, entries in enumerate(banks):
        points = [p for p in product(range(POINTS), repeat=3) if bank_of(p) == number]
        out.update(zip(points, entries[:len(points)], strict=True))
    return out


def cube_from_lattice(lattice, stock):
    """The cube held by a download buffer's lattice entries. `stock` is the identity lattice of the
    same build, which says which grid point each slot belongs to; zero slots are padding."""
    out = {}
    for new, old in zip(lattice, stock, strict=True):
        if old != (0, 0, 0):
            out[tuple(round((v - FLOOR) * 16 / span) for v, span in zip(old, SPANS, strict=True))] = tuple(new)
    if len(out) != POINTS ** 3:
        raise ValueError("the stock lattice does not hold every grid point once")
    return out


def _to_axes(rgb, encoding):
    v = [x / FULL for x in rgb]
    if encoding == "rgb":
        return [FLOOR + x * span for x, span in zip(v, SPANS, strict=True)]
    kr, kb = LUMA[encoding]
    y = kr * v[0] + (1 - kr - kb) * v[1] + kb * v[2]
    cb, cr = (v[2] - y) / (2 - 2 * kb), (v[0] - y) / (2 - 2 * kr)
    return [FLOOR + y * SPANS[0], 0x8000 + cb * SPANS[1], 0x8000 + cr * SPANS[2]]


def _from_axes(words, encoding):
    if encoding == "rgb":
        v = [(w - FLOOR) / span for w, span in zip(words, SPANS, strict=True)]
    else:
        kr, kb = LUMA[encoding]
        y = (words[0] - FLOOR) / SPANS[0]
        cb, cr = (words[1] - 0x8000) / SPANS[1], (words[2] - 0x8000) / SPANS[2]
        r, b = y + (2 - 2 * kr) * cr, y + (2 - 2 * kb) * cb
        v = [r, (y - kr * r - kb * b) / (1 - kr - kb), b]
    return [min(max(round(x * FULL), 0), FULL) for x in v]


def interpolate(cube, words):
    """Trilinear between the eight points around `words` (axis units)."""
    base, part = [], []
    for w, span in zip(words, SPANS, strict=True):
        t = min(max((w - FLOOR) * 16 / span, 0.0), 16.0)
        base.append(min(int(t), 15))
        part.append(t - base[-1])
    out = [0.0, 0.0, 0.0]
    for corner in product((0, 1), repeat=3):
        weight = 1.0
        for bit, f in zip(corner, part, strict=True):
            weight *= f if bit else 1 - f
        for c, value in enumerate(cube[tuple(b + bit for b, bit in zip(base, corner, strict=True))]):
            out[c] += weight * value
    return out


def apply(cube, rgb, encoding="ycbcr601"):
    """RGB (65280 = 1.0) through the cube. No cube means no stage."""
    if cube is None:
        return list(rgb)
    if encoding not in ENCODINGS:
        raise ValueError(f"encoding {encoding!r}")
    return _from_axes(interpolate(cube, _to_axes(rgb, encoding)), encoding)
