"""Tiny SVG helpers: an axes mapping, paths, text and escaping. Output is plain strings."""

from __future__ import annotations

import math
from dataclasses import dataclass
from xml.sax.saxutils import escape, quoteattr


def esc(s: object) -> str:
    return escape(str(s))


def attr(s: object) -> str:
    return quoteattr(str(s))


@dataclass
class Axes:
    """Maps data coordinates to a rectangle (x, y, w, h) of the SVG, y growing upward in data space."""

    x: float
    y: float
    w: float
    h: float
    xr: tuple[float, float] = (0.0, 1.0)
    yr: tuple[float, float] = (0.0, 1.0)

    def px(self, v: float) -> float:
        return self.x + (v - self.xr[0]) / (self.xr[1] - self.xr[0]) * self.w

    def py(self, v: float) -> float:
        return self.y + self.h - (v - self.yr[0]) / (self.yr[1] - self.yr[0]) * self.h

    def path(self, xs, ys) -> str:
        return "M" + " L".join(f"{self.px(a):.1f},{self.py(b):.1f}" for a, b in zip(xs, ys))

    def frame(self, xticks: list[float], yticks: list[float], fmt=lambda v: f"{v:g}", xfmt=None, xlabel: str = "", ylabel: str = "") -> str:
        out = []
        for v in yticks:
            out.append(f'<line class="gl" x1="{self.x:.1f}" x2="{self.x + self.w:.1f}" y1="{self.py(v):.1f}" y2="{self.py(v):.1f}"/>'
                       f'<text x="{self.x - 4:.1f}" y="{self.py(v) + 3.5:.1f}" text-anchor="end">{fmt(v)}</text>')
        for v in xticks:
            out.append(f'<line class="gl" y1="{self.y:.1f}" y2="{self.y + self.h:.1f}" x1="{self.px(v):.1f}" x2="{self.px(v):.1f}"/>'
                       f'<text x="{self.px(v):.1f}" y="{self.y + self.h + 13:.1f}" text-anchor="middle">{(xfmt or fmt)(v)}</text>')
        out.append(f'<line class="ax" x1="{self.x:.1f}" x2="{self.x + self.w:.1f}" y1="{self.y + self.h:.1f}" y2="{self.y + self.h:.1f}"/>'
                   f'<line class="ax" x1="{self.x:.1f}" x2="{self.x:.1f}" y1="{self.y:.1f}" y2="{self.y + self.h:.1f}"/>')
        if xlabel:
            out.append(f'<text x="{self.x + self.w:.1f}" y="{self.y + self.h + 26:.1f}" text-anchor="end">{esc(xlabel)}</text>')
        if ylabel:
            out.append(f'<text x="{self.x:.1f}" y="{self.y - 5:.1f}">{esc(ylabel)}</text>')
        return "".join(out)


def svg(width: int, height: int, body: str, title: str, desc: str = "") -> str:
    d = f"<desc>{esc(desc)}</desc>" if desc else ""
    return (f'<svg viewBox="0 0 {width} {height}" role="img" aria-label={attr(title)} xmlns="http://www.w3.org/2000/svg">'
            f"<title>{esc(title)}</title>{d}{body}</svg>")


def nice_range(lo: float, hi: float) -> tuple[float, float, list[float]]:
    """A symmetric range and ticks around zero that covers lo..hi (for deviation axes)."""
    m = max(abs(lo), abs(hi), 1e-12)
    unit = 10 ** math.floor(math.log10(m))
    top = unit * math.ceil(m / unit)
    return -top, top, [-top, 0.0, top]
