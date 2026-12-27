"""Reference transfer functions, primaries and the spectral locus (pure Python, no dependencies).

Names follow the standards: ST 2084 (PQ), ITU-R BT.2100 (HLG), IEC 61966-2-1 (sRGB), ITU-R BT.1886 (display EOTF).
All functions map a signal in [0, 1] to [0, 1] unless stated.
"""

from __future__ import annotations

import math

# --- transfer functions ----------------------------------------------------------------------------------------

_M1, _M2 = 2610 / 16384, 2523 / 4096 * 128
_C1, _C2, _C3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32


def pq_eotf(e: float) -> float:
    """ST 2084 EOTF: signal -> display light as a fraction of 10000 cd/m2."""
    p = max(e, 0.0) ** (1 / _M2)
    return (max(p - _C1, 0.0) / (_C2 - _C3 * p)) ** (1 / _M1)


def pq_oetf(y: float) -> float:
    """ST 2084 inverse EOTF: fraction of 10000 cd/m2 -> signal."""
    p = max(y, 0.0) ** _M1
    return ((_C1 + _C2 * p) / (1 + _C3 * p)) ** _M2


def hlg_oetf(e: float) -> float:
    """BT.2100 HLG OETF: scene linear -> signal."""
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    return math.sqrt(3 * e) if e <= 1 / 12 else a * math.log(12 * e - b) + c


def srgb_oetf(x: float) -> float:
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def srgb_eotf(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def bt1886_eotf(v: float, gamma: float = 2.4) -> float:
    """BT.1886 with zero black level, which is a pure power law."""
    return max(v, 0.0) ** gamma


def power_eotf(gamma: float):
    return lambda v: max(v, 0.0) ** gamma


def power_oetf(gamma: float):
    return lambda x: max(x, 0.0) ** (1 / gamma)


#: reference curves per role of a table: name -> function on [0, 1]
ENCODE_REFS = {"sRGB OETF": srgb_oetf, **{f"gamma 1/{g}": power_oetf(g) for g in (1.8, 2.0, 2.2, 2.4, 2.6)}}
DECODE_REFS = {"sRGB EOTF": srgb_eotf, "gamma 2.4 (BT.1886)": bt1886_eotf, **{f"gamma {g}": power_eotf(g) for g in (1.8, 2.0, 2.2, 2.6)}}
PQ_REFS = {"ST 2084 PQ EOTF": pq_eotf}


# --- primaries -------------------------------------------------------------------------------------------------

D65 = (0.3127, 0.3290)
D50_XYZ = (0.9642, 1.0, 0.8249)
DCI_WHITE = (0.314, 0.351)

#: name -> (R, G, B, white) CIE 1931 xy
PRIMARIES = {
    "BT.709": ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060), D65),
    "DCI-P3 (D65)": ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060), D65),
    "BT.2020": ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046), D65),
    "Adobe RGB": ((0.640, 0.330), (0.210, 0.710), (0.150, 0.060), D65),
}


def nearest_primaries(rgbw: list[tuple[float, float]]) -> tuple[str, float]:
    """Standard whose R, G, B xy are closest (max abs xy difference) to `rgbw[:3]`."""
    best = min(PRIMARIES, key=lambda n: max(abs(a - b) for p, q in zip(PRIMARIES[n][:3], rgbw[:3]) for a, b in zip(p, q)))
    return best, max(abs(a - b) for p, q in zip(PRIMARIES[best][:3], rgbw[:3]) for a, b in zip(p, q))


def triangle_area(pts: list[tuple[float, float]]) -> float:
    (x1, y1), (x2, y2), (x3, y3) = pts[:3]
    return abs((x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2)) / 2)


def xy_to_xyz(xy: tuple[float, float], y: float = 1.0) -> tuple[float, float, float]:
    x, yy = xy
    return (x * y / yy, y, (1 - x - yy) * y / yy)


def _inv3(m: list[list[float]]) -> list[list[float]]:
    a, b, c = m[0]
    d, e, f = m[1]
    g, h, i = m[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [[(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
            [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]]


def mat_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def rgb_to_xyz_matrix(rgbw: list[tuple[float, float]]) -> list[list[float]]:
    """Linear RGB -> XYZ for primaries and white given as xy (white luminance 1)."""
    cols = [xy_to_xyz(p) for p in rgbw[:3]]
    m = [[cols[c][r] for c in range(3)] for r in range(3)]
    w = xy_to_xyz(rgbw[3])
    s = [sum(_inv3(m)[r][k] * w[k] for k in range(3)) for r in range(3)]
    return [[m[r][c] * s[c] for c in range(3)] for r in range(3)]


_BRADFORD = [[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]]


def bradford_adapt(src_white_xyz: tuple[float, float, float], dst_white_xyz: tuple[float, float, float] = D50_XYZ) -> list[list[float]]:
    """Bradford chromatic adaptation matrix (XYZ -> XYZ)."""
    cs = [sum(_BRADFORD[r][k] * src_white_xyz[k] for k in range(3)) for r in range(3)]
    cd = [sum(_BRADFORD[r][k] * dst_white_xyz[k] for k in range(3)) for r in range(3)]
    diag = [[cd[i] / cs[i] if i == j else 0.0 for j in range(3)] for i in range(3)]
    return mat_mul(_inv3(_BRADFORD), mat_mul(diag, _BRADFORD))


# --- spectral locus --------------------------------------------------------------------------------------------


_LOCUS = [(380, .1741, .0050), (390, .1738, .0049), (400, .1733, .0048), (410, .1726, .0048), (420, .1714, .0051),
          (430, .1689, .0069), (440, .1644, .0109), (450, .1566, .0177), (460, .1440, .0297), (470, .1241, .0578),
          (480, .0913, .1327), (490, .0454, .2950), (500, .0082, .5384), (510, .0139, .7502), (520, .0743, .8338),
          (530, .1547, .8059), (540, .2296, .7543), (550, .3016, .6923), (560, .3731, .6245), (570, .4441, .5547),
          (580, .5125, .4866), (590, .5752, .4242), (600, .6270, .3725), (610, .6658, .3340), (620, .6915, .3083),
          (630, .7079, .2920), (640, .7190, .2809), (650, .7260, .2740), (660, .7300, .2700), (670, .7320, .2680),
          (680, .7334, .2666), (690, .7344, .2656), (700, .7347, .2653)]


def spectral_locus() -> list[tuple[int, float, float]]:
    """(wavelength nm, x, y) of the CIE 1931 2 degree spectral locus, every 10 nm from 380 to 700 (standard table)."""
    return list(_LOCUS)
