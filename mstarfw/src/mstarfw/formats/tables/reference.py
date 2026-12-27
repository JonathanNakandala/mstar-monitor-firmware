"""Standard reference curves and matrices, and the formulas that regenerate model-exact tables."""

from __future__ import annotations

import math


def pq_inverse_eotf(y: float) -> float:
    """SMPTE ST 2084 inverse EOTF: luminance as a fraction of 10000 nit to signal 0..1."""
    m1, m2 = 2610 / 16384, 2523 / 4096 * 128
    c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    p = max(y, 0.0) ** m1
    return ((c1 + c2 * p) / (1 + c3 * p)) ** m2


def pq_eotf(e: float) -> float:
    """SMPTE ST 2084 EOTF: signal 0..1 to luminance as a fraction of 10000 nit."""
    m1, m2 = 2610 / 16384, 2523 / 4096 * 128
    c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    p = max(e, 0.0) ** (1 / m2)
    return (max(p - c1, 0.0) / (c2 - c3 * p)) ** (1 / m1)


def hlg_oetf(e: float) -> float:
    """ITU-R BT.2100 HLG OETF: normalised scene light 0..1 to signal 0..1."""
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    return math.sqrt(3 * e) if e <= 1 / 12 else a * math.log(12 * e - b) + c


def srgb_oetf(x: float) -> float:
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def srgb_eotf(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def bt709_oetf(x: float) -> float:
    return 4.5 * x if x < 0.018 else 1.099 * x**0.45 - 0.099


# standard primaries: R, G, B, white (CIE xy)
D65 = (0.3127, 0.3290)
STANDARD_PRIMARIES = {
    "BT.709/sRGB": ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060), D65),
    "BT.2020": ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046), D65),
    "DCI-P3 (D65)": ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060), D65),
    "Adobe RGB": ((0.640, 0.330), (0.210, 0.710), (0.150, 0.060), D65),
}
KR_KB = {"BT.601": (0.299, 0.114), "BT.709": (0.2126, 0.0722), "BT.2020": (0.2627, 0.0593)}
YCC_PRIMARIES = {"BT.601": "BT.601 (SMPTE 170M primaries, D65)", "BT.709": "BT.709 primaries, D65", "BT.2020": "BT.2020 primaries, D65"}


def ycc_to_rgb_matrix(name: str, limited: bool) -> list[float]:
    """Standard YCbCr to RGB matrix, rows R, G, B, columns (Cr, Y, Cb) as the firmware stores it."""
    kr, kb = KR_KB[name]
    kg = 1 - kr - kb
    gy, gc = (1023 / 876, 1023 / 896) if limited else (1.0, 1.0)
    return [2 * (1 - kr) * gc, gy, 0.0, -2 * kr * (1 - kr) / kg * gc, gy, -2 * kb * (1 - kb) / kg * gc, 0.0, gy, 2 * (1 - kb) * gc]


def rgb_to_ycc_matrix(name: str, limited: bool) -> list[float]:
    """Standard RGB to YCbCr matrix, rows (Cr, Y, Cb), columns R, G, B."""
    kr, kb = KR_KB[name]
    kg = 1 - kr - kb
    ys, cs = (219 / 256, 224 / 256) if limited else (1.0, 1.0)
    return [0.5 * cs, -kg / (2 * (1 - kr)) * cs, -kb / (2 * (1 - kr)) * cs, kr * ys, kg * ys, kb * ys,
            -kr / (2 * (1 - kb)) * cs, -kg / (2 * (1 - kb)) * cs, 0.5 * cs]


def standard_matrices() -> dict[str, list[float]]:
    out: dict[str, list[float]] = {"identity": [1, 0, 0, 0, 1, 0, 0, 0, 1]}
    for n in KR_KB:
        for lim in (True, False):
            r = "limited" if lim else "full"
            out[f"{n} {r} YCbCr->RGB (Cr,Y,Cb)"] = ycc_to_rgb_matrix(n, lim)
            out[f"{n} {r} RGB->YCbCr (Cr,Y,Cb)"] = rgb_to_ycc_matrix(n, lim)
    return out


def nearest_matrix(values: list[float]) -> tuple[str, float]:
    """The standard matrix closest to `values` (max abs deviation) and that deviation."""
    best = ("", 1e9)
    for name, m in standard_matrices().items():
        dev = max(abs(a - b) for a, b in zip(values, m))
        if dev < best[1]:
            best = (name, dev)
    return best


def primaries_info(values: list[float]) -> dict:
    """Nearest standard primaries/white and the max deviation, for 8 floats Rx Ry Gx Gy Bx By Wx Wy."""
    best = ("", 1e9)
    for name, (r, g, b, w) in STANDARD_PRIMARIES.items():
        ref = [*r, *g, *b, *w]
        dev = max(abs(a - c) for a, c in zip(values, ref))
        if dev < best[1]:
            best = (name, dev)
    return {"nearest_standard": best[0], "max_deviation_xy": best[1], "white_point": [values[6], values[7]],
            "primaries": {"R": values[0:2], "G": values[2:4], "B": values[4:6]}}


# ----------------------------------------------------------------------------------------------------------------
# Models (formulas that reproduce the Dell tables exactly)

_EXPONENT = {2.4: 0.4166666}  # 2.4 only reproduces with the 7-digit literal


def gamma_entries(power: float | None) -> list[int]:
    out = []
    for i in range(256):
        x = i / 255
        y = (12.92 * x if i <= 1 else 1.055 * x ** (1 / 2.4) - 0.055) if power is None else x ** _EXPONENT.get(power, 1 / power)
        out.append(round(16320 * y))
    return out


def _tone_entries(name: str) -> list[int]:
    al = 1023 / 1024
    a, b, c = 0.17883277, 0.28466892, 0.55991073

    def f(u: float) -> float:
        if name == "log100":
            return (math.log10(u) + 2) / 2 if u > 0 else -1.0
        if name == "log316":
            return (math.log10(u) + 2.5) / 2.5 if u > 0 else -1.0
        return math.sqrt(3 * u) if u <= 1 / 12 else a * math.log(12 * u - b) + c

    return [max(0, round(2**32 * al * f(i / 512 / al))) for i in range(513)]


_BIG_EXP_SEGMENTS = [32768, 16384, 8192, 4096, 2048, 1024, 512, 256, 128, 64, 32, 16, 16, 16, 16, 16, 8, 4, 4, 4, 4, 4, 4]
_LOG_BREAKS = [(0, 32, 1), (32, 64, 2), (64, 256, 4), (256, 512, 8), (512, 2048, 16), (2048, 4096, 32), (4096, 65536, 64)]


def _big_exp_entries() -> list[int]:
    out: list[int] = []
    for s, n in enumerate(_BIG_EXP_SEGMENTS):
        out += [round((2**32 - 1) * math.exp(-(s + i / (n - 1)))) for i in range(n)]
    out.append(round((2**32 - 1) * math.exp(-len(_BIG_EXP_SEGMENTS))))
    return out


def _log_table_entries() -> list[int]:
    xs: list[int] = []
    for a, b, s in _LOG_BREAKS:
        xs += list(range(a, b, s))
    xs.append(65536)
    return [0xFFFFFFFF] + [round(2**22 * math.log(65536 / x)) for x in xs[1:]]


_MODELS = {
    "tone_log100": lambda: _tone_entries("log100"),
    "tone_log316": lambda: _tone_entries("log316"),
    "tone_hlg": lambda: _tone_entries("hlg"),
    "ln1p": lambda: [round(65536 * math.log(1 + i / 1024)) for i in range(1025)],
    "exp": lambda: [round(65536 * math.exp(i / 2048)) for i in range(2049)],
    "big_exp": _big_exp_entries,
    "log_table": _log_table_entries,
}
