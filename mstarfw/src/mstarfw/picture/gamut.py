"""Gamut coverage and white points: the sums behind `mstarfw gamut` (pure Python).

Points are CIE 1931 xy unless a name says u'v' (CIE 1976 UCS). Coverage is how much of a standard's triangle the panel's
triangle overlaps; the area ratio is only the two sizes divided, and says nothing about where they lie.
"""

from __future__ import annotations

import math

from mstarfw.core.errors import MstarfwError

from . import references as ref

Point = tuple[float, float]

#: label -> R, G, B (xy). Display P3 has the primaries of DCI-P3 with the D65 white.
STANDARDS: dict[str, list[Point]] = {
    label: list(ref.PRIMARIES[key][:3]) for label, key in (("sRGB / BT.709", "BT.709"), ("Display P3", "DCI-P3 (D65)"),
                                                          ("Adobe RGB", "Adobe RGB"), ("BT.2020", "BT.2020"))}
#: the values of the Dell UP2718Q menu's Color Temp. row (docs/chip/modes.md), in kelvin
MENU_TEMPERATURES = (5000, 5700, 6500, 7500, 9300, 10000)


def uv(p: Point) -> Point:
    """CIE 1976 u', v' of an x, y point."""
    d = -2 * p[0] + 12 * p[1] + 3
    return 4 * p[0] / d, 9 * p[1] / d


def xy_of_uv(p: Point) -> Point:
    d = 6 * p[0] - 16 * p[1] + 12
    return 9 * p[0] / d, 4 * p[1] / d


def area(poly: list[Point]) -> float:
    return abs(_signed_area(poly))


def _signed_area(poly: list[Point]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1])) / 2


def intersect(subject: list[Point], clip: list[Point]) -> list[Point]:
    """Overlap of two convex polygons (Sutherland-Hodgman); empty when they do not meet."""
    turn = 1 if _signed_area(clip) > 0 else -1
    out = list(subject)
    for a, b in zip(clip, clip[1:] + clip[:1]):
        def side(p, a=a, b=b):
            return turn * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))

        prev, out = out, []
        for p, q in zip(prev, prev[1:] + prev[:1]):
            sp, sq = side(p), side(q)
            if sp >= 0:
                out.append(p)
            if (sp >= 0) != (sq >= 0):
                t = sp / (sp - sq)
                out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
        if not out:
            return []
    return out


def coverage(panel: list[Point], standard: list[Point], space: str) -> tuple[float, float]:
    """(share of `standard` the panel overlaps, panel area / standard area), both in percent, in "xy" or "uv"."""
    if space == "uv":
        panel, standard = [uv(p) for p in panel], [uv(p) for p in standard]
    common = intersect(list(standard), list(panel))
    whole = area(standard)
    return (100 * area(common) / whole if common else 0.0), 100 * area(panel) / whole


def table(panel: list[Point]) -> list[dict]:
    """One row per standard: coverage and area ratio in both diagrams."""
    rows = []
    for name, std in STANDARDS.items():
        cov_uv, ratio_uv = coverage(panel, std, "uv")
        cov_xy, ratio_xy = coverage(panel, std, "xy")
        rows.append({"standard": name, "coverage_uv": cov_uv, "coverage_xy": cov_xy, "area_ratio_uv": ratio_uv, "area_ratio_xy": ratio_xy})
    return rows


# --- input check ---------------------------------------------------------------------------------------------------


def locus() -> list[Point]:
    """The outline of all visible colours: the spectral locus, closed by the straight line of purples."""
    return [(x, y) for _, x, y in ref.spectral_locus()]


def _visible(p: Point, slack: float = 0.01) -> bool:
    """Inside the outline, or within `slack` of it (the table has a point every 10 nm, the true curve bulges out)."""
    poly, inside, near = locus(), False, False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            inside = not inside
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
        near = near or math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy) <= slack
    return inside or near


def check_panel(red: Point, green: Point, blue: Point, white: Point | None = None) -> None:
    """Refuse primaries that no monitor can have, saying what is wrong."""
    named = {"red": red, "green": green, "blue": blue, **({"white": white} if white else {})}
    for name, p in named.items():
        if not all(math.isfinite(v) and 0 < v < 1 for v in p) or p[0] + p[1] > 1:
            raise MstarfwError(f"{name} {p[0]:g},{p[1]:g} is not a chromaticity: x and y must be above 0, and x + y at most 1")
        if not _visible(p):
            raise MstarfwError(f"{name} {p[0]:g},{p[1]:g} is outside all visible colours")
    if not (red[0] > max(green[0], blue[0]) and green[1] > max(red[1], blue[1])):
        raise MstarfwError("red, green and blue look swapped: red must have the largest x, green the largest y")
    if area([red, green, blue]) < 0.01:
        raise MstarfwError("red, green and blue lie almost on one line: they span no range of colours")
    if white and area(intersect([(white[0] - 1e-4, white[1] - 1e-4), (white[0] + 1e-4, white[1] - 1e-4), (white[0], white[1] + 1e-4)],
                                [red, green, blue])) <= 0:
        raise MstarfwError(f"white {white[0]:g},{white[1]:g} is outside the triangle of red, green and blue")


def parse_xy(text: str, name: str) -> Point:
    try:
        x, y = (float(v) for v in text.split(","))
    except ValueError:
        raise MstarfwError(f"--{name} must be two numbers as x,y (for example 0.64,0.33), not {text!r}") from None
    return x, y


def edid_chromaticity(block: bytes) -> list[Point]:
    """R, G, B, white of an EDID base block (bytes 25 to 34, ten bits each). Nothing else of the block is read."""
    low = (block[25] << 8) | block[26]
    values = [((block[27 + i] << 2) | (low >> (14 - 2 * i) & 3)) / 1024 for i in range(8)]
    return [(values[2 * i], values[2 * i + 1]) for i in range(4)]


# --- white points --------------------------------------------------------------------------------------------------


def daylight(t: float) -> Point:
    """CIE daylight (D series) chromaticity at correlated colour temperature `t`, 4000 to 25000 K (CIE 15)."""
    if not 4000 <= t <= 25000:
        raise ValueError("the daylight formula holds from 4000 to 25000 K")
    if t <= 7000:
        x = -4.6070e9 / t**3 + 2.9678e6 / t**2 + 0.09911e3 / t + 0.244063
    else:
        x = -2.0064e9 / t**3 + 1.9018e6 / t**2 + 0.24748e3 / t + 0.237040
    return x, -3.000 * x * x + 2.870 * x - 0.275


def black_body(t: float) -> Point:
    """Chromaticity of a black body at `t` kelvin, 4000 to 25000 K (cubic fit of Kim and others, 2002)."""
    if not 4000 <= t <= 25000:
        raise ValueError("this part of the fit holds from 4000 to 25000 K")
    x = -3.0258469e9 / t**3 + 2.1070379e6 / t**2 + 0.2226347e3 / t + 0.240390
    return x, 3.0817580 * x**3 - 5.87338670 * x**2 + 3.75112997 * x - 0.37001483


_LMS = ((1688, 2146, 262), (683, 2951, 462), (99, 309, 3688))  # BT.2100, from BT.2020 RGB, in 1/4096


def itp(p: Point, nits: float) -> tuple[float, float, float]:
    """I, T, P of BT.2124 for a colour of chromaticity `p` and luminance `nits`."""
    to_rgb = ref._inv3(ref.rgb_to_xyz_matrix(list(ref.PRIMARIES["BT.2020"])))
    xyz = ref.xy_to_xyz(p, nits)
    rgb = [sum(to_rgb[r][k] * xyz[k] for k in range(3)) for r in range(3)]
    l, m, s = (ref.pq_oetf(sum(_LMS[r][k] * rgb[k] for k in range(3)) / 4096 / 10000) for r in range(3))
    ct = (6610 * l - 13613 * m + 7003 * s) / 4096
    cp = (17933 * l - 17390 * m - 543 * s) / 4096
    return 0.5 * l + 0.5 * m, 0.5 * ct, cp


def delta_e_itp(a: Point, b: Point, nits: float = 100.0) -> float:
    """ITU-R BT.2124: 1 is the smallest difference that can be seen under the most critical conditions."""
    return 720 * math.dist(itp(a, nits), itp(b, nits))


def ring(centre: Point = ref.D65, step: float = 1.0, nits: float = 100.0, points: int = 72) -> list[Point]:
    """u'v' points around `centre` (xy) that differ from it by `step` delta E ITP at equal luminance."""
    c, out = uv(centre), []
    for k in range(points):
        a = 2 * math.pi * k / points
        low, high = 0.0, 0.05
        for _ in range(40):
            mid = (low + high) / 2
            q = xy_of_uv((c[0] + mid * math.cos(a), c[1] + mid * math.sin(a)))
            low, high = (mid, high) if delta_e_itp(centre, q, nits) < step else (low, mid)
        out.append((c[0] + low * math.cos(a), c[1] + low * math.sin(a)))
    return out
