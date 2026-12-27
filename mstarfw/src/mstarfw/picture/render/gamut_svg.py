"""The two pictures of `mstarfw gamut` as standalone SVG: gamuts in the u'v' diagram, and the whites around D65.

Each picture has its own light background, so that it reads the same in a light and a dark page.
"""

from __future__ import annotations

import math

from .. import gamut as g
from .. import references as ref
from .svg import esc

INK, SOFT, FAINT, GRID, SURFACE = "#191919", "#5c5c5c", "#c2c2c2", "#e7e7e7", "#ffffff"
#: standard -> (colour, dash pattern); the colours pass a colour-blindness check as a set, the dashes tell them apart too
DRAWN = {"sRGB / BT.709": ("#257de0", "9 4"), "Display P3": ("#e06a1f", "3 3"), "BT.2020": ("#a3205f", "")}


class _Canvas:
    def __init__(self, width: int, height: int, title: str, desc: str):
        self.parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
                      'font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="15">',
                      f"<title>{esc(title)}</title>", f"<desc>{esc(desc)}</desc>", f'<rect width="{width}" height="{height}" fill="{SURFACE}"/>']

    def line(self, a, b, colour, width=1.0, dash=""):
        self.parts.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{colour}" stroke-width="{width}"'
                          + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def shape(self, points, colour, width=2.0, dash="", closed=True):
        text = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        self.parts.append(f'<{"polygon" if closed else "polyline"} points="{text}" fill="none" stroke="{colour}" stroke-width="{width}" '
                          'stroke-linejoin="round"' + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def dot(self, p, r, fill, ring=SURFACE):
        self.parts.append(f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{r}" fill="{fill}" stroke="{ring}" stroke-width="1.5"/>')

    def text(self, x, y, words, size=15, anchor="start", fill=INK, weight="normal"):
        halo = f' stroke="{SURFACE}" stroke-width="4" paint-order="stroke"'
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" font-weight="{weight}"{halo}>'
                          f"{esc(words)}</text>")

    def document(self) -> str:
        return "\n".join([*self.parts, "</svg>"]) + "\n"


def _plot(s: _Canvas, left, top, unit, u_range, v_range, step):
    """Grid and ticks of a u'v' area with equal units on both axes; returns the mapping to the picture."""
    width, height = (u_range[1] - u_range[0]) * unit, (v_range[1] - v_range[0]) * unit

    def at(p):
        return left + (p[0] - u_range[0]) * unit, top + height - (p[1] - v_range[0]) * unit

    for axis, (lo, hi) in enumerate((u_range, v_range)):
        for k in range(math.ceil(lo / step - 1e-9), math.floor(hi / step + 1e-9) + 1):
            v = k * step
            if axis == 0:
                x = at((v, v_range[0]))[0]
                s.line((x, top), (x, top + height), GRID)
                s.text(x, top + height + 18, f"{v:g}", 13, "middle", SOFT)
            else:
                y = at((u_range[0], v))[1]
                s.line((left, y), (left + width, y), GRID)
                s.text(left - 8, y + 4, f"{v:g}", 13, "end", SOFT)
    s.line((left, top + height), (left + width, top + height), FAINT)
    s.line((left, top), (left, top + height), FAINT)
    s.text(left + width, top + height + 38, "u'", 14, "end")
    s.text(left - 8, top - 10, "v'", 14, "end")
    return at


def gamut_picture(panel: list[g.Point], label: str, white: g.Point | None = None) -> str:
    """Outline of the visible colours, the standards and the panel in u'v', with the coverage numbers below."""
    s = _Canvas(720, 880, f"Colour ranges of sRGB, Display P3, BT.2020 and {label}",
                "CIE 1976 u'v' diagram: the outline of all visible colours, with triangles for the standards and the panel.")
    s.text(16, 28, "Which colours each standard and the panel span", 19, weight="bold")
    s.text(16, 50, "CIE 1976 u'v'. The outer line holds every colour the eye can see; numbers on it are wavelengths in nm.", 13, fill=SOFT)
    at = _plot(s, 52, 84, 950, (0.0, 0.66), (0.0, 0.61), 0.1)
    loc = ref.spectral_locus()
    s.shape([at(g.uv((x, y))) for _, x, y in loc], SOFT, 1.5)
    for wl, x, y in loc:
        if wl in (400, 460, 480, 500, 520, 540, 560, 580, 600, 700):
            p, c = at(g.uv((x, y))), at((0.22, 0.42))
            length = math.dist(p, c)
            dx, dy = (p[0] - c[0]) / length, (p[1] - c[1]) / length
            s.line(p, (p[0] + 5 * dx, p[1] + 5 * dy), SOFT, 1.5)
            s.text(p[0] + 16 * dx, p[1] + 16 * dy + 4, str(wl), 12, "middle", SOFT)
    for name, (colour, dash) in DRAWN.items():
        s.shape([at(g.uv(p)) for p in g.STANDARDS[name]], colour, 2.5, dash)
    s.shape([at(g.uv(p)) for p in panel], INK, 2.5)
    for p in panel:
        s.dot(at(g.uv(p)), 4, INK)
    for p in g.STANDARDS["BT.2020"]:
        s.dot(at(g.uv(p)), 4.5, DRAWN["BT.2020"][0])
    s.dot(at(g.uv(ref.D65)), 4, SURFACE, INK)
    x, y = at(g.uv(ref.D65))
    s.text(x + 9, y + 4, "D65 white", 13)
    if white:
        s.dot(at(g.uv(white)), 3.5, INK)

    # the notes sit in the empty corner below the line of purples
    for k, words in enumerate(("Each BT.2020 corner lies on the outline:", "it is light of one wavelength",
                               "(630, 532, 467 nm). A screen reaches it", "only with light that narrow, such as",
                               "lasers; broader light falls inside.")):
        s.text(440, 525 + 18 * k, words, 13, fill=DRAWN["BT.2020"][0])
    for k, words in enumerate(("Display P3 holds all of sRGB and is", "far smaller than BT.2020.")):
        s.text(440, 635 + 18 * k, words, 13)

    top = 730
    for x, words in ((300, "covered, u'v'"), (440, "covered, xy"), (600, "area ratio, u'v'")):
        s.text(x, top, words, 13, "end", SOFT)
    s.line((16, top + 8), (600, top + 8), FAINT)
    for k, row in enumerate(g.table(panel)):
        y, name = top + 28 + 21 * k, row["standard"]
        if name in DRAWN:
            s.line((16, y - 5), (52, y - 5), DRAWN[name][0], 2.5, DRAWN[name][1])
        s.text(62, y, name if name in DRAWN else f"{name} (not drawn)", 14)
        for x, key in ((300, "coverage_uv"), (440, "coverage_xy"), (600, "area_ratio_uv")):
            s.text(x, y, f"{row[key]:.1f} %", 14, "end")
    y = top + 28 + 21 * len(g.STANDARDS)
    s.line((16, y - 5), (52, y - 5), INK, 2.5)
    s.text(62, y, label, 14, weight="bold")
    s.text(16, y + 24, "Covered: share of the standard that lies inside the panel's triangle. Area ratio: only the two sizes.", 13, fill=SOFT)
    return s.document()


def white_picture(white: g.Point | None = None, label: str = "Panel", measured: dict[str, g.Point] | None = None) -> str:
    """The daylight and black body lines around D65, the menu's temperatures, and the delta E ITP 1 ring.

    `measured`: whites read from a monitor, by name. A name such as "5000 K" is joined to its place on the daylight line.
    """
    s = _Canvas(720, 820, "White points from warm to cool: daylight, black body, D65 and the menu's colour temperatures",
                "A part of the CIE 1976 u'v' diagram with the line of daylight whites, the black body line and a small ring around D65.")
    s.text(16, 28, "Whites from warm to cool", 19, weight="bold")
    s.text(16, 50, "A small part of the CIE 1976 u'v' diagram. Dots: where each menu name falls by definition" + ("; squares: measured." if measured else ", not measured."), 13, fill=SOFT)
    u_range, v_range = (0.170, 0.230), (0.430, 0.500)
    at = _plot(s, 70, 90, 9300, u_range, v_range, 0.01)
    temps = [4800 + 100 * k for k in range(0, 73)]
    day = [at(p) for p in (g.uv(g.daylight(t)) for t in temps) if u_range[0] <= p[0] <= u_range[1] and v_range[0] <= p[1] <= v_range[1]]
    body = [at(p) for p in (g.uv(g.black_body(t)) for t in temps) if u_range[0] <= p[0] <= u_range[1] and v_range[0] <= p[1] <= v_range[1]]
    s.shape(body, SOFT, 2, "5 4", closed=False)
    s.shape(day, INK, 2, closed=False)
    for t in g.MENU_TEMPERATURES:
        x, y = at(g.uv(g.daylight(t)))
        s.dot((x, y), 5, INK)
        name = "6500 K and D65" if t == 6500 else f"{t} K"
        s.text(x - 12, y - 6, name, 15, "end", weight="bold" if t == 6500 else "normal")
    s.shape([at(p) for p in g.ring()], "#a3205f", 2)
    x, y = at(g.uv(ref.D65))
    s.line((x + 9, y + 9), (x + 48, y + 46), "#a3205f", 1)
    for k, words in enumerate(("Ring: delta E ITP 1 from D65", "at 100 cd/m2. Inside it the", "difference is hard or impossible to see.")):
        s.text(x + 52, y + 56 + 18 * k, words, 13, fill="#a3205f")
    s.text(*(lambda p: (p[0] + 6, p[1] + 16))(at((0.1712, 0.4380))), "cooler (bluer)", 14, fill=SOFT)
    s.text(*at((0.2150, 0.4975)), "warmer (yellower)", 14, fill=SOFT)
    if white:
        p = g.uv(white)
        if u_range[0] <= p[0] <= u_range[1] and v_range[0] <= p[1] <= v_range[1]:
            x, y = at(p)
            s.parts.append(f'<path d="M{x - 6:.1f},{y - 6:.1f} l12,12 m0,-12 l-12,12" stroke="#257de0" stroke-width="3" fill="none"/>')
            s.text(x + 10, y + 5, f"{label}: white", 14, fill="#257de0")
        else:
            s.text(80, 110, f"{label}: white lies outside this part", 14, fill="#257de0")
    for name, point in (measured or {}).items():
        x, y = at(g.uv(point))
        if name.removesuffix(" K").isdigit():
            s.line(at(g.uv(g.daylight(int(name.removesuffix(" K"))))), (x, y), "#257de0", 1.5)
            words = ""
        else:
            words = name
        s.parts.append(f'<rect x="{x - 5:.1f}" y="{y - 5:.1f}" width="10" height="10" fill="#257de0" stroke="#ffffff"/>')
        if words:
            s.text(x + 12, y + 5, words, 14, fill="#257de0")
    s.line((70, 788), (106, 788), INK, 2)
    s.text(116, 793, "daylight (CIE D series), D65 lies on it", 14)
    s.line((420, 788), (456, 788), SOFT, 2, "5 4")
    s.text(466, 793, "black body (glowing object)", 14)
    return s.document()
