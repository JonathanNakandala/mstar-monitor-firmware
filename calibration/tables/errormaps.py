"""Draws which colours are wrong, and by how much, in each HDR mode, as SVG. Reads files only; nothing is opened or sent.

    PYTHONPATH=calibration python -m tables.errormaps                  # into docs/dell-up2718q/images
    PYTHONPATH=calibration python -m tables.errormaps --check          # are the committed pictures up to date?
    PYTHONPATH=calibration python -m tables.errormaps --out OTHERFOLDER

The same maps for another monitor, from your own readings: yourmaps.py.

A dot sits where the asked colour is on the u'v' chart. Its area is the error. Every mode is judged against the light its
signal asks for (BT.2020 PQ). The readings are in readings/: hdr-modes.json, and the `check` part of reference.json and zoned.json.
Nothing is drawn if the averages of the readings are not the published ones of journey.json."""

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from liveloop.colour import pq_nits
from liveloop.model import BT2020, delta_e_itp
from liveloop.stock_path import StockPath

from . import common, journey, zoned
from .figures import uv
from .svg import FAINT, GRID, INK, SOFT, Svg

OUT = journey.OUT
READINGS = common.READINGS / "hdr-modes.json"
LIMIT = 330 * 1.01  # cd/m2: up to here Dell's modes are scored, as a steady backlight gives no more
STEPS = ((5, "#84b9f3"), (10, "#519ced"), (40, "#2370cd"), (math.inf, "#0f4a96"))  # error up to, colour
SIZE = 1.15  # radius of a dot of error 1; the area grows with the error
U, V = (0.05, 0.56), (0.12, 0.63)
BAND_ROW = 214  # height of a row of the picture by brightness
DARKEST = 0.39  # cd/m2: below this nothing is drawn
SHOWN = ("normal", "vivid", "uncalibrated", "calibrated", "zoned", "pleasing")  # the first four read the same colours
BANDS = ((DARKEST, 4.5, "below 4.5"), (4.5, 50, "4.5 to 50"), (50, 150, "50 to 150"), (150, 1e4, "above 150"))


@dataclass(frozen=True)
class Mode:
    name: str
    note: str
    signal: np.ndarray  # PQ, as it reached the monitor
    XYZ: np.ndarray
    can: np.ndarray  # is the colour one the panel can show?
    dark: np.ndarray  # below 4.5 cd/m2, by the rule its published score uses
    limit: float  # cd/m2: the scored range ends here
    scored: bool = True

    @property
    def wanted(self) -> np.ndarray:
        return pq_nits(self.signal) @ BT2020.T

    @property
    def level(self) -> np.ndarray:
        """Brightness asked of the strongest channel, cd/m2."""
        return pq_nits(self.signal).max(axis=1)

    @property
    def grey(self) -> np.ndarray:
        return np.ptp(self.signal, axis=1) < 1e-9

    @property
    def counted(self) -> np.ndarray:
        """The colours and greys behind the published averages."""
        return self.can & ~self.dark & (self.level <= self.limit)

    def error(self) -> np.ndarray:
        return delta_e_itp(np.maximum(self.XYZ, 1e-3), self.wanted)

    def error_of_colour(self) -> np.ndarray:
        """The error left when the asked colour is given the brightness that was read."""
        seen = np.maximum(self.XYZ, 1e-3)
        return delta_e_itp(seen, self.wanted * (seen[:, 1] / self.wanted[:, 1])[:, None])

    def score(self, error: np.ndarray, which: str) -> tuple[int, float, float]:
        chosen = error[self.counted & (self.grey if which == "greys" else ~self.grey)]
        return len(chosen), float(chosen.mean()), float(chosen.max())


def load(path: Path = READINGS) -> dict[str, Mode]:
    """Readings brighter than a mode can get are left out, and those below 0.4 cd/m2."""
    panel, out = StockPath.load(), {}

    def add(key, name, note, signal, XYZ, peak, limit, can=None, scored=True):
        signal, XYZ = np.array(signal, dtype=float), np.array(XYZ, dtype=float)
        top = pq_nits(signal).max(axis=1)
        wanted = pq_nits(signal) @ BT2020.T
        dark = wanted.max(axis=1) < common.DARK
        if can is None:  # journey.rule, but by its place on the chart alone: `limit` looks after the brightness
            can, dark = panel.reach(wanted, below=0.002, above=np.inf), top < common.DARK
        keep = (top <= peak * 1.01) & (top >= DARKEST)
        out[key] = Mode(name, note, signal[keep], XYZ[keep], can[keep], dark[keep], limit, scored)

    recorded = json.loads(path.read_text(encoding="utf-8"))["modes"]
    for key, name, note, peak in (("normal", "Dell's HDR Normal", "local dimming", 855), ("vivid", "Dell's HDR Vivid", "local dimming", 1057),
                                  ("uncalibrated", "Reference", "before calibration", 330),
                                  ("calibrated", "Reference", "calibrated, steady backlight", 330)):
        rows = recorded[key]["rows"]
        add(key, name, note, [r[1:4] for r in rows], [r[4:] for r in rows], peak, LIMIT)
    signal, XYZ = zip(*((r["asked"], r["XYZ"]) for r in common.recorded("reference")[1]), strict=True)
    add("reference", "Reference", "calibrated, steady backlight", signal, XYZ, 330, LIMIT, panel.reach(pq_nits(np.array(signal)) @ BT2020.T))
    runs, check = common.recorded("zoned")
    signal, XYZ = (np.array([r[k] for r in check]) for k in ("asked", "XYZ"))
    front = zoned.front_of(runs)[0]
    can = front.model.reach(pq_nits(signal) @ BT2020.T / zoned.backlight(front.q, signal)[:, None]) | (np.ptp(signal, axis=1) < 1e-9)
    add("zoned", "Reference zoned", "calibrated, local dimming", signal, XYZ, 850, 850 * 1.01, can)
    rows = recorded["pleasing"]["rows"]
    add("pleasing", "Pleasing", "calibrated, local dimming", [r[1:4] for r in rows], [r[4:] for r in rows], 1020, LIMIT, scored=False)
    return out


def verify(modes: dict[str, Mode], data: dict) -> None:
    """The readings must give the published scores."""
    published = {"normal": data["reference"][0], "vivid": data["vivid"], "uncalibrated": data["reference"][1],
                 "reference": data["reference"][-1], "zoned": data["zoned"][-1]}
    for key, row in published.items():
        for which in ("greys", "colours"):
            mine = modes[key].score(modes[key].error(), which)
            if mine[0] != row[which][0] or np.abs(np.subtract(mine[1:], row[which][1:])).max() > 0.0101:
                raise ValueError(f"{key}, {which}: the readings give {mine}, published are {row[which]}")


def shade(error: float) -> str:
    return next(colour for top, colour in STEPS if error <= top)


def radius(error: float) -> float:
    return round(SIZE * math.sqrt(max(error, 0.5)), 2)


def dot(s: Svg, x: float, y: float, error: float, can: bool) -> None:
    r = radius(error)
    if can:
        s.circle(x, y, r, shade(error), "#ffffff" if r > 4 else INK, 1 if r > 4 else 0.6)
    else:
        side = r * math.sqrt(math.pi)  # the area of the circle
        s.rect(x - side / 2, y - side / 2, side, side, "none", shade(error))
        s.rect(x - side / 2 + 1, y - side / 2 + 1, max(side - 2, 0.1), max(side - 2, 0.1), "none", shade(error))


def halo(s: Svg, x: float, y: float, words: str) -> None:
    """Text with a white edge, so that it reads over lines."""
    s.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="12" font-weight="bold" fill="{INK}" stroke="#ffffff" stroke-width="3" '
                   f'paint-order="stroke">{words}</text>')


class Chart:
    """An empty u'v' chart: grid, the triangle of the panel, and where the colours lie. `corners`: XYZ of the panel's red, green
    and blue; without it the Dell's, and none are drawn if it is empty."""

    def __init__(self, s: Svg, left: float, top: float, size: float, ticks: tuple[bool, bool], corners=None):
        self.s, self.left, self.top, self.size = s, left, top, size
        for v in (0.1, 0.2, 0.3, 0.4, 0.5):
            s.line(self.x(v), top, self.x(v), top + size, GRID)
            if ticks[0]:
                s.text(self.x(v), top + size + 14, f"{v:g}", size=11, anchor="middle", fill=SOFT)
        for v in (0.2, 0.3, 0.4, 0.5, 0.6):
            s.line(left, self.y(v), left + size, self.y(v), GRID)
            if ticks[1]:
                s.text(left - 5, self.y(v) + 4, f"{v:g}", size=11, anchor="end", fill=SOFT)
        corners = [uv(c) for c in (StockPath.load().panel_primaries().T if corners is None else corners)]
        if corners:
            s.path([(self.x(u), self.y(v)) for u, v in [*corners, corners[0]]], FAINT, 1.5)

    def x(self, u: float) -> float:
        return self.left + self.size * (u - U[0]) / (U[1] - U[0])

    def y(self, v: float) -> float:
        return self.top + self.size * (V[1] - v) / (V[1] - V[0])

    def words(self) -> None:
        for name, u, v, anchor in (("green", 0.07, 0.61, "start"), ("red", 0.555, 0.562, "end"), ("blue", 0.215, 0.135, "start")):
            self.s.text(self.x(u), self.y(v), name, size=11, fill=SOFT, anchor=anchor)

    def dots(self, mode: Mode, chosen: np.ndarray, error: np.ndarray, *, trail: bool = False, every: bool = False) -> None:
        """Large dots first, so that small ones stay visible. The worst of the counted ones gets its number."""
        order = sorted(np.flatnonzero(chosen), key=lambda i: -error[i])
        spots = {i: uv(mode.wanted[i]) for i in order}
        for i in order:
            dot(self.s, self.x(spots[i][0]), self.y(spots[i][1]), error[i], mode.can[i])
        if trail:
            for i in order:
                seen = uv(mode.XYZ[i])
                self.s.line(self.x(spots[i][0]), self.y(spots[i][1]), self.x(seen[0]), self.y(seen[1]), INK, 1.2)
                self.s.circle(self.x(seen[0]), self.y(seen[1]), 1.8, INK)
        counted = [i for i in order if mode.counted[i] or every and mode.can[i]]
        if counted:
            self.number(error, counted[0], order, spots)

    def number(self, error: np.ndarray, i: int, order: list[int], spots: dict) -> None:
        """The error beside dot i, on the side where it covers the least of the other dots."""
        words = f"{error[i]:.{0 if error[i] >= 10 else 1}f}"
        x, y, r, wide = self.x(spots[i][0]), self.y(spots[i][1]), radius(error[i]) + 4, 7 * len(words)
        places = ((x + r, y + 4), (x - r - wide, y + 4), (x - wide / 2, y - r), (x - wide / 2, y + r + 9))

        def covered(place) -> float:
            left, base = place
            total = 100.0 if left + wide > self.left + self.size or left < self.left else 0.0
            for j in order:
                a, b, near = self.x(spots[j][0]), self.y(spots[j][1]), radius(error[j]) + 1
                wide_over = min(a + near, left + wide) - max(a - near, left)
                high_over = min(b + near, base) - max(b - near, base - 10)
                total += max(wide_over, 0) * max(high_over, 0) if j != i else 0
            return total

        halo(self.s, *min(places, key=covered), words)


def legend(s: Svg, y: float, square: str = "square: outside what the panel can show") -> None:
    s.text(10, y + 5, "error, delta E ITP:", size=13)
    x = 134
    for error, words in ((3, "3"), (8, "8"), (30, "30"), (100, "100")):
        dot(s, x, y, error, True)
        s.text(x + radius(error) + 5, y + 5, words, size=13)
        x += 2 * radius(error) + 36
    if square:
        dot(s, 345, y, 30, False)
        s.text(358, y + 5, square, size=13)


def pair(score: tuple[int, float, float]) -> str:
    _, average, worst = score
    digits = 0 if worst >= 10 and average >= 10 else 1
    return f"{average:.{digits}f} / {worst:.{digits}f}"


def summary(mode: Mode, error: np.ndarray, which: str) -> str:
    return pair(mode.score(error, which))


def greys(s: Svg, left: float, strip: float, size: float, mode: Mode, error: np.ndarray, span: float = 3700) -> None:
    """The greys on a line, by the brightness asked for: from 0.35 cd/m2 to `span` times that."""

    def x(nits):
        return left + 8 + (size - 16) * math.log(nits / 0.35) / math.log(span)

    s.line(left, strip, left + size, strip, FAINT)
    for v in (1, 10, 100, 1000):
        s.line(x(v), strip - 13, x(v), strip + 13, GRID)
        s.text(x(v), strip + 27, f"{v:,}", size=11, fill=SOFT, anchor="middle")
    for i in sorted(np.flatnonzero(mode.grey), key=lambda i: -error[i]):
        dot(s, x(mode.level[i]), strip, error[i], True)
    s.text(left, strip + 43, "greys, by brightness asked, cd/m2", size=11, fill=SOFT)


def by_mode(modes: dict[str, Mode]) -> Svg:
    pitch, size, block = 241, 226, 372
    s = Svg(760, 2 * block + 122, "Error of every colour read, one u'v' chart for each HDR mode, greys below each chart")
    s.text(10, 24, "Which colours are off, mode by mode", size=17, weight="bold")
    legend(s, 50)
    s.text(10, 80, "A dot is a colour asked for. The bigger and darker, the further off it was shown.", size=13, fill=SOFT)
    for k, mode in enumerate(modes[key] for key in SHOWN):
        left, top = 32 + k % 3 * pitch, 142 + k // 3 * block
        error = mode.error()
        s.text(left, top - 38, mode.name, size=15, weight="bold")
        s.text(left, top - 23, mode.note, size=12, fill=SOFT)
        s.text(left, top - 8, f"greys {summary(mode, error, 'greys')}, colours {summary(mode, error, 'colours')}" if mode.scored
               else "not scored: brighter on purpose", size=12)
        chart = Chart(s, left, top, size, (True, k % 3 == 0))
        chart.words()
        chart.dots(mode, ~mode.grey, error)
        greys(s, left, top + size + 38, size, mode, error)
    y = 2 * block + 96
    s.text(10, y, "Measured, one unit. The same colours in the first four charts, others in the last two. Charts: u' across, v' up.",
           size=12, fill=SOFT)
    s.text(10, y + 17, "Grey triangle: the panel's range (calculated). Numbers: average / worst, from 4.5 cd/m2 up, without squares.",
           size=12, fill=SOFT)
    return s


def band_rows(s: Svg, rows: list[Mode], corners=None) -> int:
    """A row of charts for each mode, one chart for each band of brightness. Returns the height of the rows."""
    pitch, size, corners = 181, 168, corners or [None] * len(rows)
    for c, (_, _, words) in enumerate(BANDS):
        s.text(36 + c * pitch, 88, f"{words} cd/m2", size=13, weight="bold")
    for r, mode in enumerate(rows):
        top, error = 124 + r * BAND_ROW, mode.error()
        s.text(36, top - 14, ", ".join(filter(None, (mode.name, mode.note))), size=13)
        for c, (low, high, _) in enumerate(BANDS):
            here = ~mode.grey & (mode.level >= low) & (mode.level < high)
            left, shown = 36 + c * pitch, error[here & mode.can]
            chart = Chart(s, left, top, size, (r == len(rows) - 1, c == 0), corners[r])
            if here.any():
                chart.dots(mode, here, error, every=True)
                if len(shown):
                    s.text(left + size - 4, top + size - 20, f"{shown.mean():.1f} / {shown.max():.1f}", size=12, anchor="end")
                s.text(left + size - 4, top + size - 6, f"of {len(shown)}", size=11, anchor="end", fill=SOFT)
            else:
                s.text(chart.x(0.24), chart.y(0.44), "not measured", size=12, anchor="middle", fill=SOFT)
    return len(rows) * BAND_ROW


def by_brightness(modes: dict[str, Mode]) -> Svg:
    rows = [modes[k] for k in ("normal", "reference", "zoned")]
    s = Svg(760, len(rows) * BAND_ROW + 150, "Error of every colour read, by brightness: Dell's HDR Normal, Reference and Reference zoned")
    s.text(10, 24, "The same dots, split by brightness", size=17, weight="bold")
    legend(s, 50)
    y = band_rows(s, rows) + 122
    s.text(10, y, "Measured, one unit. Brightness: asked of the strongest of red, green and blue. Colours only, no greys.", size=12, fill=SOFT)
    s.text(10, y + 17, "Numbers: average / worst of the colours the panel can show (round dots). Each row has its own test colours.", size=12, fill=SOFT)
    return s


def colour_alone(modes: dict[str, Mode]) -> Svg:
    pitch, size, block = 374, 340, 404
    s = Svg(760, 2 * block + 108, "Error of colour alone, brightness set aside, in four HDR modes")
    s.text(10, 24, "Colour alone: what is left of the error when brightness is set aside", size=17, weight="bold")
    legend(s, 50)
    for k, key in enumerate(("normal", "vivid", "pleasing", "calibrated")):
        mode = modes[key]
        left, top, error = 36 + k % 2 * pitch, 112 + k // 2 * block, mode.error_of_colour()
        s.text(left, top - 24, mode.name, size=15, weight="bold")
        full = f"with brightness {summary(mode, mode.error(), 'colours')}" if mode.scored else "made brighter on purpose"
        s.text(left, top - 8, f"colours {summary(mode, error, 'colours')}   ({full})", size=12)
        chart = Chart(s, left, top, size, (True, k % 2 == 0))
        chart.words()
        chart.dots(mode, mode.level >= common.DARK, error, trail=True)
    y = 2 * block + 80
    s.text(10, y, "Line: from the colour asked for to the colour read (small black dot). Greys: the dots at u' 0.198, v' 0.468. From 4.5 cd/m2 up.",
           size=12, fill=SOFT)
    s.text(10, y + 17, "Calculated from the readings of one unit. Numbers: average / worst of the colours the panel can show, up to 330 cd/m2.",
           size=12, fill=SOFT)
    return s


DRAWN = {"colour-error-by-mode": by_mode, "colour-error-by-mode-and-brightness": by_brightness, "colour-error-without-brightness": colour_alone}


def pictures(modes: dict[str, Mode]) -> dict[str, str]:
    return {name: draw(modes).document() for name, draw in DRAWN.items()}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tables.errormaps", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--check", action="store_true", help="write nothing; fail if a picture is not what would be drawn")
    args = parser.parse_args(argv)
    modes = load()
    verify(modes, journey.load())
    stale = 0
    for name, text in pictures(modes).items():
        path = args.out / f"{name}.svg"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(f"out of date: {path}")
                stale = 1
        else:
            args.out.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(path)
    return stale


if __name__ == "__main__":
    sys.exit(main())
