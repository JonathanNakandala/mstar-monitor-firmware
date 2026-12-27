"""The few SVG shapes `figures.py` needs. No library."""

import math
from xml.sax.saxutils import escape

INK, SOFT, FAINT, GRID, SURFACE = "#191919", "#5c5c5c", "#c2c2c2", "#e7e7e7", "#ffffff"
BLUE, ORANGE = "#257de0", "#f47230"


class Svg:
    def __init__(self, width: int, height: int, title: str):
        self.parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
                      f'role="img" font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="15">',
                      f"<title>{escape(title)}</title>", f'<rect width="{width}" height="{height}" fill="{SURFACE}"/>']

    def line(self, x1, y1, x2, y2, stroke, width=1.0, dash: str = "") -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" '
                          f'stroke-width="{width}"{extra}/>')

    def path(self, points, stroke, width=2.0) -> None:
        text = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        self.parts.append(f'<polyline points="{text}" fill="none" stroke="{stroke}" stroke-width="{width}"/>')

    def circle(self, x, y, r, fill, stroke: str = "", width=1.0) -> None:
        extra = f' stroke="{stroke}" stroke-width="{width}"' if stroke else ""
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}"{extra}/>')

    def rect(self, x, y, w, h, fill, stroke: str = "") -> None:
        extra = f' stroke="{stroke}"' if stroke else ""
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}"{extra}/>')

    def arrow(self, x1, y1, x2, y2, colour) -> None:
        self.line(x1, y1, x2, y2, colour, 2)
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 4:
            return
        ux, uy, head = (x2 - x1) / length, (y2 - y1) / length, min(7, length)
        bx, by = x2 - ux * head, y2 - uy * head
        points = f"{x2:.1f},{y2:.1f} {bx - uy * head / 2:.1f},{by + ux * head / 2:.1f} {bx + uy * head / 2:.1f},{by - ux * head / 2:.1f}"
        self.parts.append(f'<polygon points="{points}" fill="{colour}"/>')

    def text(self, x, y, words, *, size=15, anchor="start", fill=INK, weight="normal", turn=False) -> None:
        extra = f' transform="rotate(-90 {x:.1f} {y:.1f})"' if turn else ""
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" '
                          f'font-weight="{weight}"{extra}>{escape(words)}</text>')

    def document(self) -> str:
        return "\n".join([*self.parts, "</svg>"]) + "\n"


def axes(s: Svg, area, x_range, y_range, x_ticks, y_ticks, x_name: str, y_name: str = "", *, log: bool = False, grid: bool = True):
    """Grid, ticks and names. Returns the x scale, or (x, y) if `y_range` is given."""
    left, top, width, height = area

    def x(v):
        low, high = x_range
        share = math.log(v / low) / math.log(high / low) if log else (v - low) / (high - low)
        return left + width * share

    def y(v):
        return top + height - height * (v - y_range[0]) / (y_range[1] - y_range[0])

    for v in x_ticks:
        if grid:
            s.line(x(v), top, x(v), top + height, GRID)
        s.text(x(v), top + height + 18, f"{v:g}", size=13, anchor="middle", fill=SOFT)
    for v in y_ticks:
        if grid:
            s.line(left, y(v), left + width, y(v), GRID)
        s.text(left - 8, y(v) + 5, f"{v:g}", size=13, anchor="end", fill=SOFT)
    s.line(left, top + height, left + width, top + height, FAINT)
    s.line(left, top, left, top + height, FAINT)
    if x_name:
        s.text(left + width / 2, top + height + 40, x_name, size=14, anchor="middle")
    if y_name:
        s.text(left - 44, top + height / 2, y_name, size=14, anchor="middle", turn=True)
    return x if y_range is None else (x, y)
