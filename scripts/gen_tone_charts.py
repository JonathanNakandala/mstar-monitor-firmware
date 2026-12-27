#!/usr/bin/env python3
"""Draw the pictures of docs/chip/tone-curves.md as SVG. Opens no device.

  poetry run python scripts/gen_tone_charts.py --dell FILE      # reads the tables out of your own firmware file
  poetry run python scripts/gen_tone_charts.py --tables FOLDER  # or uses a folder `mstarfw tables extract` wrote

Without either, only the pictures that need no firmware are drawn. The project's curves come from the menu's source
(firmware/menu, firmware/recipes/hdr_tone), the readings from calibration/tables/readings.

New white readings (CSV files of calibration/patches/measure.py) replace one mode's readings of one patch size in
white-levels.json, and the pictures are drawn again:

  poetry run python scripts/gen_tone_charts.py --take zoned 25 FILE.csv [FILE.csv ...]
The pictures have their own white background, so that they read the same in a light and a dark page.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "docs/chip/images"
READINGS = REPO / "calibration/tables/readings"
WHITE = READINGS / "white-levels.json"
MAC_SCALE = 2.01  # the Mac's HDR factor when the readings were taken: signal = requested x this
X_FULL = 0xFF00  # input position of signal 1.0, as in hdr_tone.c
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
RED, GREEN = "#ec4647", "#008a17"  # only for the three channels of the sky picture
STATIC = ("tone_hlg", "tone_log100", "tone_log316")
TABLES = (*STATIC, "dlc16_default", "dlc16_lift", "fald_vivid_output", "fald_normal_output")

def _svg_module():
    spec = importlib.util.spec_from_file_location("tone_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = _svg_module()


# ---- the curves -----------------------------------------------------------------------------------------------------

M1, M2, C1, C2, C3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128


def pq_nits(signal: float) -> float:
    p = max(signal, 0.0) ** (1 / M2)
    return 10000 * (max(p - C1, 0) / (C2 - C3 * p)) ** (1 / M1)


def pq_signal(nits: float) -> float:
    y = (nits / 10000) ** M1
    return ((C1 + C2 * y) / (1 + C3 * y)) ** M2


def pq_position(nits: float) -> int:
    """As the menu code: a 10-bit PQ code (the firmware's own table; here the formula) as an input position."""
    return round(pq_signal(nits) * 1023) * X_FULL // 1023


def eetf(x: int, source: int, target: int) -> int:
    """hdr_tone.c's roll-off (BT.2390) on input positions, in the same integer steps."""
    mul = lambda a, b: a * b >> 16
    if x >= source:
        return target
    e, top = (x << 16) // source, (target << 16) // source
    knee = top + (top >> 1) - 0x8000
    if e <= knee:
        return x
    t = ((e - knee) << 16) // (0x10000 - knee)
    t2 = mul(t, t)
    t3 = mul(t2, t)
    h01 = 3 * t2 - 2 * t3
    p = mul(0x10000 - h01, knee) + mul(t3 + t - 2 * t2, 0x10000 - knee) + mul(h01, top)
    return min(p * source >> 16, target)


def constant(path: str, name: str) -> int:
    found = re.search(rf"#define {name} (\d+)u", (REPO / path).read_text(encoding="utf-8"))
    if not found:
        raise SystemExit(f"error: {name} not found in {path}")
    return int(found.group(1))


def look(name: str) -> list[int]:
    text = (REPO / "firmware/menu/look_default.h").read_text(encoding="utf-8")
    body = re.search(rf"look_{name}\[65\] = \{{(.*?)\}};", text, re.S)
    table = [int(v) for v in re.findall(r"\d+", body.group(1))]
    if len(table) != 65:
        raise SystemExit(f"error: look_{name} has {len(table)} entries, not 65")
    return table


def along(table: list[int], x: int) -> int:
    step = X_FULL // 64
    i = x // step
    if i >= 64:
        return table[64]
    return table[i] + (table[i + 1] - table[i]) * (x - i * step) // step


def reference_passes(nits: float, clip: int) -> float:
    """What the Reference modes' first table passes on: the signal up to the limit (no block curve, no roll-off)."""
    return min(nits, pq_nits(pq_position(clip) / X_FULL))


def pleasing_passes(nits: float, source: int, table: list[int] | None) -> float:
    """What Pleasing's first table passes on, cd/m2 (full scale 1200), for content with this peak."""
    peak = constant("firmware/recipes/hdr_tone/hdr_tone.c", "REF_NITS")
    target, x = pq_position(peak), round(pq_signal(nits) * X_FULL)
    if source > peak:
        x = eetf(x, pq_position(source), target)
    else:
        x = min(x, target)
    if table:
        x = min(x, along(table, x))
    return min(pq_nits(x / X_FULL), pq_nits(target / X_FULL))


def stock_vivid_passes(nits: float, mastered: float) -> float:
    """Stock Vivid's first table on the same 1200 scale: it divides by the mastering peak when that is higher."""
    peak = constant("firmware/recipes/hdr_tone/hdr_tone.c", "REF_NITS")
    top = max(mastered, peak)
    return min(nits, top) * peak / top


def example_rolloff(nits: float, source: float = 1000, screen: float = 330) -> float:
    """A textbook BT.2390 roll-off in floating point, for the first picture. No monitor's curve."""
    top = pq_signal(screen) / pq_signal(source)
    e = min(pq_signal(nits) / pq_signal(source), 1)
    knee = 1.5 * top - 0.5
    if e > knee:
        t = (e - knee) / (1 - knee)
        e = ((2 * t**3 - 3 * t**2 + 1) * knee + (t**3 - 2 * t**2 + t) * (1 - knee) + (-2 * t**3 + 3 * t**2) * top)
    return pq_nits(e * pq_signal(source))


def measured_greys(mode: str) -> list[tuple[float, float]]:
    """(cd/m2 asked, cd/m2 read) of the greys of the check run, which no table was built from."""
    data = json.loads((REPO / f"calibration/tables/readings/{mode}.json").read_text())["check"]
    return [(pq_nits(r["asked"][0]), r["XYZ"][1]) for r in data if max(r["asked"]) - min(r["asked"]) < 1e-9]


def stock_greys(mode: str) -> list[tuple[float, float]]:
    """(cd/m2 asked, cd/m2 read) of the monitor as sold: `normal` or `vivid`."""
    data = json.loads((REPO / "calibration/tables/readings/stock-greys.json").read_text())
    return [tuple(pair) for pair in data[mode]]


def patch_size(name: str) -> int:
    """The patch size, % of the screen, that the `about` text of a readings file states."""
    about = json.loads((READINGS / f"{name}.json").read_text())["about"]
    return int(re.search(r"(\d+) % of the screen", about).group(1))


def white_series(mode: str, white: dict) -> dict[int, list[tuple[float, float]]]:
    """Patch size -> (cd/m2 asked, cd/m2 read) of one mode in white-levels.json."""
    return {s["window"]: sorted((a, b) for a, b in s["points"]) for s in white["series"] if s["mode"] == mode}


def mode_series(mode: str, white: dict) -> dict[int, list[tuple[float, float]]]:
    """Patch size -> readings of one of the five HDR modes, from 0.5 cd/m2 up. Sizes are never mixed in one list."""
    if mode in ("normal", "vivid"):
        return {patch_size("stock-greys"): stock_greys(mode)}
    found = white_series(mode, white)
    if mode in ("reference", "zoned"):
        # the greys of the check run fill in below the first of the newer readings of the same patch size
        size = patch_size(mode)
        newer = found.get(size, [])
        first = newer[0][0] if newer else math.inf
        found[size] = sorted(p for p in measured_greys(mode) if 0.5 <= p[0] < 0.99 * first) + newer
    return dict(sorted(found.items()))


def fault(points: list[tuple[float, float]]) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """(the highest reading before, the lowest reading of the fall) if a higher signal gives over 2 % less light."""
    top = None
    for i, point in enumerate(points):
        if top and point[1] < 0.98 * top[1]:
            low = point
            for later in points[i + 1:]:
                if later[1] > low[1]:
                    break
                low = later
            return top, low
        if not top or point[1] >= top[1]:
            top = point
    return None


def take(mode: str, window: int, files: list[Path], white: Path = WHITE, scale: float = MAC_SCALE) -> int:
    """Replace one mode's readings of one patch size by the settled whites of these CSV files. Returns how many."""
    data = json.loads(white.read_text(encoding="utf-8"))
    points, dates = {}, []
    for path in sorted(files, key=lambda f: f.name):
        with path.open(newline="", encoding="utf-8") as handle:
            rows = csv.DictReader(handle)
            missing = {"mode", "window_pct", "r", "g", "b", "requested_nits", "phase", "Y"} - set(rows.fieldnames or ())
            if missing:
                raise SystemExit(f"error: {path.name} has no column {', '.join(sorted(missing))}")
            for row in rows:
                grey = float(row["r"]) == float(row["g"]) == float(row["b"]) > 0
                if row["mode"] == "pq" and row["phase"] == "settled" and grey and float(row["window_pct"]) == window:
                    points[round(float(row["requested_nits"]) * scale, 1)] = round(float(row["Y"]), 1)
        stamp = re.match(r"(\d{4})(\d\d)(\d\d)-", path.name)
        if stamp:
            dates.append("-".join(stamp.groups()))
    if not points:
        raise SystemExit(f"error: no settled white PQ readings on a {window} % patch in these files")
    entry = {"mode": mode, "window": window, "date": max(dates, default=None),
             "points": [[a, b] for a, b in sorted(points.items())]}
    data["series"] = [s for s in data["series"] if (s["mode"], s["window"]) != (mode, window)] + [entry]
    data["series"].sort(key=lambda s: (s["mode"], s["window"]))
    white.write_text(white_text(data), encoding="utf-8")
    return len(points)


def white_text(data: dict) -> str:
    """One series a line."""
    series = ",\n".join("  " + json.dumps(s) for s in data["series"])
    return f'{{\n "about": {json.dumps(data["about"])},\n "series": [\n{series}\n ]\n}}\n'


def model_greys(curve_off: bool) -> list[tuple[float, float]]:
    """(cd/m2 into stock's tone curve, share of full light) by the fitted model of stock's HDR Normal."""
    import numpy as np

    sys.path.insert(0, str(REPO / "calibration"))
    from liveloop.stock_path import TONE_AT, Condition, StockPath

    nits = np.exp(np.linspace(TONE_AT[0], TONE_AT[-1], 160))
    out = StockPath.load().stock(np.repeat(nits[:, None], 3, 1), Condition(curve_off=curve_off))
    return list(zip(nits.tolist(), out[:, 1].tolist(), strict=True))


# ---- drawing --------------------------------------------------------------------------------------------------------


class Panel:
    def __init__(self, svg, top: float, height: float, x, y, *, title: str, x_name: str, y_name: str, log: bool,
                 left: float = 78, width: float = 610):
        """x, y: (low, high, ticks)."""
        self.s, self.left, self.top, self.width, self.height, self.log = svg, left, top, width, height, log
        self.xr, self.yr = x[:2], y[:2]
        svg.text(left - 62, top - (14 if width > 400 else 30), title, size=16, weight="bold")
        for v in x[2]:
            svg.line(self.x(v), top, self.x(v), top + height, S.GRID)
            svg.text(self.x(v), top + height + 18, f"{v:,g}", size=13, anchor="middle", fill=S.SOFT)
        for v in y[2]:
            svg.line(self.left, self.y(v), self.left + self.width, self.y(v), S.GRID)
            svg.text(self.left - 8, self.y(v) + 5, f"{v:,g}", size=13, anchor="end", fill=S.SOFT)
        svg.line(self.left, top + height, self.left + self.width, top + height, S.FAINT)
        svg.line(self.left, top, self.left, top + height, S.FAINT)
        svg.text(self.left + self.width / 2, top + height + 38, x_name, size=14, anchor="middle")
        svg.text(left - 56, top + height / 2, y_name, size=14, anchor="middle", turn=True)

    def _share(self, v, r):
        v = min(max(v, r[0]), r[1])
        return math.log(v / r[0]) / math.log(r[1] / r[0]) if self.log else (v - r[0]) / (r[1] - r[0])

    def x(self, v):
        return self.left + self.width * self._share(v, self.xr)

    def y(self, v):
        return self.top + self.height * (1 - self._share(v, self.yr))

    def line(self, points, colour, width=2.0, dash: str = "") -> None:
        low = self.yr[0] * (1 - 1e-9)  # below the frame: left out, not drawn flat along the axis
        text = " ".join(f"{self.x(a):.1f},{self.y(b):.1f}" for a, b in points if b >= low)
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.s.parts.append(f'<polyline points="{text}" fill="none" stroke="{colour}" stroke-width="{width}"{extra}/>')

    def mark(self, x: float, y: float, colour, shape: str) -> None:
        if shape == "circle":
            self.s.circle(x, y, 4.5, colour, "#ffffff", 1.5)
        elif shape == "open square":  # a dot under it stays visible
            self.s.rect(x - 5, y - 5, 10, 10, "none", colour)
        elif shape == "square":
            self.s.rect(x - 4.5, y - 4.5, 9, 9, colour, "#ffffff")
        elif shape == "diamond":
            corners = f"{x:.1f},{y - 6.5:.1f} {x + 6.5:.1f},{y:.1f} {x:.1f},{y + 6.5:.1f} {x - 6.5:.1f},{y:.1f}"
            self.s.parts.append(f'<polygon points="{corners}" fill="{colour}" stroke="#ffffff"/>')
        else:
            corners = f"{x:.1f},{y - 6:.1f} {x + 5.5:.1f},{y + 4:.1f} {x - 5.5:.1f},{y + 4:.1f}"
            self.s.parts.append(f'<polygon points="{corners}" fill="{colour}" stroke="#ffffff"/>')

    def marks(self, points, colour, shape: str = "circle") -> None:
        for a, b in points:
            self.mark(self.x(a), self.y(b), colour, shape)

    def legend(self, rows, x: float = 12, y: float = 16) -> None:
        """rows of (words, colour, dash or mark shape)."""
        for i, (words, colour, kind) in enumerate(rows):
            left, mid = self.left + x, self.top + y + 19 * i
            self.s.rect(left - 4, mid - 10, 40 + 6.9 * len(words), 19, "#ffffff")
            if kind in ("circle", "square", "open square", "triangle", "diamond"):
                self.mark(left + 12, mid, colour, kind)
            else:
                self.s.line(left, mid, left + 26, mid, colour, 2.5, kind)
            self.s.text(left + 34, mid + 4, words, size=13)


def geometric(low: float, high: float, n: int = 240) -> list[float]:
    return [low * (high / low) ** (i / (n - 1)) for i in range(n)]


NITS_IN, NITS_OUT = "brightness asked for, cd/m2", "cd/m2"


def chart_idea():
    s = S.Svg(720, 420, "A 1,000 cd/m2 film on a 330 cd/m2 screen: clipping against a gentle roll-off")
    p = Panel(s, 50, 310, (10, 1000, (10, 30, 100, 330, 1000)), (10, 1000, (10, 30, 100, 330, 1000)),
              title="A 1,000 cd/m2 film on a 330 cd/m2 screen (computed example)", x_name=NITS_IN,
              y_name="brightness shown, cd/m2", log=True)
    x = geometric(10, 1000)
    p.line([(10, 330), (1000, 330)], S.FAINT, 1.5, "2 3")
    p.line([(v, v) for v in x], S.SOFT, 1.5, "6 4")
    p.line([(v, min(v, 330)) for v in x], BLUE, 2.5)
    p.line([(v, example_rolloff(v)) for v in x], ORANGE, 2.5, "")
    p.legend([("shown as asked (needs a 1,000 cd/m2 screen)", S.SOFT, "6 4"), ("clipped at 330", BLUE, ""),
              ("rolled off (BT.2390)", ORANGE, "")])
    s.text(p.x(1000) - 6, p.y(330) - 8, "the screen's peak", size=13, anchor="end", fill=S.SOFT)
    return s


def srgb(share: float) -> int:
    v = 12.92 * share if share <= 0.0031308 else 1.055 * share ** (1 / 2.4) - 0.055
    return round(255 * v)


def sky_rows() -> list[tuple[str, tuple[float, float, float]]]:
    asked, screen = (200.0, 400.0, 600.0), 330.0
    return [("Asked for", asked), ("Each channel cut off alone", tuple(min(v, screen) for v in asked)),
            ("All three scaled alike", tuple(v * screen / max(asked) for v in asked))]


def chart_hue():
    s = S.Svg(720, 400, "A blue sky of 200, 400 and 600 cd/m2 on a screen that gives 330: two ways to fit it")
    s.text(16, 28, "A blue sky on a screen that gives 330 cd/m2 per channel", size=16, weight="bold")
    x = lambda v: 250 + 350 * v / 600
    for i, (name, rgb) in enumerate(sky_rows()):
        top = 58 + 104 * i
        s.text(16, top + 16, name, weight="bold")
        colour = "#" + "".join(f"{srgb(v / 600):02x}" for v in rgb)
        s.rect(16, top + 28, 120, 48, colour)
        for k, (value, fill, channel) in enumerate(zip(rgb, (RED, GREEN, BLUE), ("red", "green", "blue"), strict=True)):
            y = top + 8 + 26 * k
            s.text(x(0) - 8, y + 14, channel, size=13, anchor="end", fill=S.SOFT)
            s.rect(x(0), y, x(value) - x(0), 18, fill)
            s.text(x(value) + 8, y + 14, f"{value:g}", size=13)
    s.line(x(330), 52, x(330), 350, S.INK, 1.5, "6 4")
    s.text(x(330), 368, "screen's limit, 330", size=13, anchor="middle")
    s.text(16, 390, "Swatches: the colour of each set, all drawn to one scale (600 = the brightest your screen shows).",
           size=13, fill=S.SOFT)
    return s


def chart_static(tables):
    s = S.Svg(720, 430, "Three static tone tables found in a firmware file")
    ticks = (0, 0.25, 0.5, 0.75, 1)
    p = Panel(s, 50, 320, (0, 1, ticks), (0, 1, ticks), title="Static tone tables in the file (use by the Dell not known)",
              x_name="input, share of full", y_name="output, share of full", log=False)
    rows = []
    for name, label, colour, dash in (("tone_hlg", "tone_hlg: the HLG curve", BLUE, ""),
                                      ("tone_log100", "tone_log100: log, 100 to 1", ORANGE, "8 4"),
                                      ("tone_log316", "tone_log316: log, 316 to 1", AQUA, "2 3")):
        values = tables[name]
        p.line([(i / (len(values) - 1), v) for i, v in enumerate(values)], colour, 2.5, dash)
        rows.append((label, colour, dash))
    p.legend(rows, x=360, y=250)
    return s


DELL = "Dell UP2718Q"


def chart_brightness(tables, monitor=DELL):
    s = S.Svg(720, 430, f"The 16-point brightness curves of the {monitor} file")
    ticks = (0, 64, 128, 192, 255)
    p = Panel(s, 50, 320, (0, 255, ticks), (0, 255, ticks), title=f"16-point brightness curves in the file ({monitor})",
              x_name="brightness in, 0 to 255 (point positions inferred)", y_name="brightness out", log=False)
    rows = [("default: a straight line", S.SOFT, "6 4")]
    p.line([(16 * i + 8, 255 * v) for i, v in enumerate(tables["dlc16_default"])], S.SOFT, 1.5, "6 4")
    if "dlc16_lift" in tables:
        lift = [(16 * i + 8, 255 * v) for i, v in enumerate(tables["dlc16_lift"])]
        p.line(lift, BLUE, 2.5)
        p.marks(lift, BLUE)
        rows.append(("lift: read as the HDR Normal curve (inferred)" if monitor == DELL else "lift", BLUE, "circle"))
    p.legend(rows)
    return s


def chart_backlight(tables, monitor=DELL):
    s = S.Svg(720, 430, f"The backlight output curves in the {monitor} file")
    dell = monitor == DELL
    ticks = (0, 64, 128, 192, 255)
    p = Panel(s, 50, 320, (0, 255, ticks), (0, 255, ticks), title="Backlight output curves in the file (not pixel curves)",
              x_name="zone level in, 0 to 255", y_name="backlight level out", log=False)
    rows = []
    for name, label, colour, dash in (("fald_vivid_output", "HDR Vivid: loaded from the file" if dell else "the table that is HDR Vivid's on the Dell", BLUE, ""),
                                      ("fald_normal_output", "HDR Normal: a unit loads its own instead" if dell else "the table that is HDR Normal's on the Dell", ORANGE, "8 4")):
        if name in tables:
            p.line([(i, 255 * v) for i, v in enumerate(tables[name])], colour, 2.5, dash)
            rows.append((label, colour, dash))
    p.legend(rows, x=260, y=250)
    return s


def chart_model():
    s = S.Svg(720, 430, "Stock HDR Normal's handling of greys as the fitted model has it")
    p = Panel(s, 50, 320, (0.15, 1100, (0.3, 1, 3, 10, 30, 100, 300, 1000)),
              (0.001, 1.2, (0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1)),
              title="Stock HDR Normal, greys: model fitted to one unit", x_name="cd/m2 going into stock's tone curve",
              y_name="share of full light", log=True)
    p.line(model_greys(False), BLUE, 2.5)
    p.line(model_greys(True), ORANGE, 2.5, "8 4")
    p.legend([("model: tone curve and brightness curve", BLUE, ""), ("model: brightness curve switched off", ORANGE, "8 4")])
    return s


def chart_passed():
    s = S.Svg(720, 830, "What the first table passes on, from the code: stock and the custom menu's HDR modes")
    ticks = (10, 30, 100, 300, 1000, 4000)
    axis = (10, 4000, ticks)
    x = geometric(10, 4000)
    a = Panel(s, 50, 300, axis, axis, title="Reference modes (from code)", x_name=NITS_IN, y_name="passed on, cd/m2", log=True)
    ref = constant("firmware/menu/curves.c", "REFERENCE_CLIP")
    zoned = constant("firmware/menu/curves.c", "ZONED_CLIP")
    a.line([(v, v) for v in x], S.SOFT, 1.5, "6 4")
    a.line([(v, reference_passes(v, zoned)) for v in x], ORANGE, 2.5, "8 4")
    a.line([(v, reference_passes(v, ref)) for v in x], BLUE, 2.5)
    a.legend([("stock Normal: everything", S.SOFT, "6 4"), (f"Reference zoned: up to {zoned}", ORANGE, "8 4"),
              (f"Reference: up to {ref}", BLUE, "")])
    b = Panel(s, 450, 300, axis, axis, title="Pleasing, for content mastered at 4,000 cd/m2 (from code)", x_name=NITS_IN,
              y_name="passed on, cd/m2 of 1200", log=True)
    b.line([(v, stock_vivid_passes(v, 4000)) for v in x], S.SOFT, 1.5, "6 4")
    rows = [("stock Vivid", S.SOFT, "6 4")]
    for name, table, colour, dash in (("look Vivid", None, ORANGE, "8 4"), ("look Lively (default)", look("lively"), BLUE, ""),
                                      ("look Natural", look("natural"), AQUA, "2 3")):
        b.line([(v, pleasing_passes(v, 4000, table)) for v in x], colour, 2.5, dash)
        rows.append((f"Pleasing, {name}", colour, dash))
    b.legend(rows)
    s.text(16, 818, "Stock's later stages act on these numbers, so this is not what the screen shows.", size=13, fill=S.SOFT)
    return s


MODES = (("normal", "HDR Normal (stock)"), ("vivid", "HDR Vivid (stock)"), ("reference", "Reference"),
         ("zoned", "Reference zoned"), ("pleasing", "Pleasing (Lively)"))
FAULT_FILL = "#fde3cf"


def chart_screen(white: dict | None = None):
    white = white or json.loads(WHITE.read_text(encoding="utf-8"))
    s = S.Svg(720, 1080, "White read from the screen against white asked for, in the five HDR modes")
    s.text(16, 26, "White: asked for by the signal, and read from the screen (measured)", size=16, weight="bold")
    s.line(16, 46, 44, 46, S.SOFT, 1.5, "6 4")
    s.text(52, 50, "read as asked", size=13)
    s.circle(176, 46, 3.5, BLUE)
    s.text(186, 50, "one reading; lines join readings of one patch size only", size=13)
    axis_x = (0.5, 5000, (1, 10, 100, 1000))
    axis_y = (0.3, 2000, (1, 10, 100, 1000))
    places = [(left, top) for top in (112, 440, 768) for left in (78, 430)]
    styles = ((BLUE, "circle", ""), (ORANGE, "open square", "7 4"))
    for (mode, name), (left, top) in zip(MODES, places):
        series = mode_series(mode, white)
        p = Panel(s, top, 230, axis_x, axis_y, title=name, x_name=NITS_IN, y_name="read, cd/m2", log=True,
                  left=left, width=262)
        sizes = " and ".join(f"{size} %" for size in series)
        s.text(left - 62, top - 12, f"patch of {sizes} of the screen", size=13, fill=S.SOFT)
        found = [fault(points) for points in series.values()] if mode == "zoned" else []  # the one known fault
        for before, _ in filter(None, found):
            s.rect(p.x(before[0]), top, p.x(axis_x[1]) - p.x(before[0]), p.height, FAULT_FILL)
            s.text(p.x(axis_x[1]) - 4, p.y(30), "known fault", size=13, anchor="end")
        p.line([(v, v) for v in (0.5, 2000)], S.SOFT, 1.5, "6 4")
        for (colour, shape, dash), points in zip(styles, series.values()):
            p.line(points, colour, 2, dash)
            for a, b in points:
                if shape == "circle":
                    s.circle(p.x(a), p.y(b), 3.5, colour, "#ffffff", 1)
                else:
                    p.mark(p.x(a), p.y(b), colour, shape)
        if len(series) > 1:
            p.legend([(f"{size} % patch", colour, shape) for size, (colour, shape, _) in zip(series, styles)],
                     x=150, y=178)
        if mode == "reference":
            highest = max(b for points in series.values() for _, b in points)
            s.text(p.x(5000) - 4, p.y(30), f"stops at about {round(highest, -1):,.0f}", size=13, anchor="end")
    zoned_close_up(s, mode_series("zoned", white), *places[5])
    return s


def zoned_close_up(s, series, left: float, top: float) -> None:
    """The bright end of Reference zoned on linear axes, where the fall and the climb can be seen."""
    size, points = max(series.items(), key=lambda item: max(a for a, _ in item[1]))
    points = [(a, b) for a, b in points if a >= 500]
    high_x = math.ceil(max(a for a, _ in points) / 1000 - 0.05) * 1000
    low = math.floor(min(b for _, b in points) / 200) * 200
    high = math.ceil(max(b for _, b in points) / 200) * 200
    p = Panel(s, top, 230, (500, high_x * 1.02, tuple(range(1000, high_x + 1, 1000))),
              (low, high, tuple(range(low, high + 1, 100 if high - low <= 600 else 200))),
              title="Reference zoned, bright end", x_name=NITS_IN, y_name="read, cd/m2", log=False, left=left, width=262)
    s.text(left - 62, top - 12, f"{size} % patch, linear axes", size=13, fill=S.SOFT)
    p.line([(v, v) for v in (max(500, low), min(high, high_x))], S.SOFT, 1.5, "6 4")
    p.line(points, BLUE, 2)
    for a, b in points:
        s.circle(p.x(a), p.y(b), 3.5, BLUE, "#ffffff", 1)
    found = fault(points)
    if found:
        before, dip = found
        end = points[-1]
        s.text(p.x(before[0]), p.y(before[1]) - 10, f"{before[1]:,.0f}", size=13, anchor="middle")
        s.text(p.x(dip[0]), p.y(dip[1]) + 20, f"{dip[1]:,.0f}", size=13, anchor="middle")
        if end[1] > before[1]:
            s.text(p.x(end[0]) - 8, p.y(end[1]) - 6, f"{end[1]:,.0f}", size=13, anchor="end")
        s.text(left + 262 - 4, top + 230 - 28, "known fault of the", size=13, anchor="end")
        s.text(left + 262 - 4, top + 230 - 12, "mode's 3D table", size=13, anchor="end")


# ---- files ----------------------------------------------------------------------------------------------------------


def read_tables(folder: Path) -> dict[str, list[float]]:
    """id -> values (share of full) from a folder written by `mstarfw tables extract` (json)."""
    found = {}
    for name in TABLES:
        path = folder / "tables" / f"{name}.json"
        if path.is_file():
            found[name] = json.loads(path.read_text(encoding="utf-8"))["values"]
    return found


def extract(firmware: Path) -> dict[str, list[float]]:
    sys.path.insert(0, str(REPO / "scripts"))
    import gen_support_tables as support

    with tempfile.TemporaryDirectory() as tmp:
        only = [a for name in TABLES for a in ("--only", name)]
        code, _, said = support.mstarfw(["tables", "extract", str(firmware), "--out", f"{tmp}/x", "--format", "json", *only])
        if code:
            raise SystemExit(f"error: no tables read from {firmware.name}: {said.strip()}")
        return read_tables(Path(tmp) / "x")


def charts(tables: dict, monitor: str = DELL) -> dict:
    out = {"tone-idea": chart_idea(), "tone-hue": chart_hue(), "tone-code": chart_passed(), "tone-measured": chart_screen(),
           "tone-stock-model": chart_model()}
    if all(name in tables for name in STATIC):
        out["tone-static-tables"] = chart_static(tables)
    if "dlc16_default" in tables:
        out["tone-brightness-curves"] = chart_brightness(tables, monitor)
    if "fald_vivid_output" in tables or "fald_normal_output" in tables:
        out["tone-backlight-curves"] = chart_backlight(tables, monitor)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--dell", type=Path, metavar="FILE", help="your firmware file, by default a Dell UP2718Q's; for another monitor give --dell-name too")
    source.add_argument("--tables", type=Path, metavar="FOLDER", help="a folder `mstarfw tables extract` wrote")
    parser.add_argument("--dell-name", default=DELL, metavar="NAME", help="the monitor the file belongs to, as the pictures name it")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--take", nargs="+", metavar=("MODE PATCH", "CSV"),
                        help="reference, zoned or pleasing, the patch size in %%, and CSV files: replace those readings")
    parser.add_argument("--scale", type=float, default=MAC_SCALE, help="with --take: signal = requested brightness x this")
    args = parser.parse_args(argv)
    if args.take:
        mode, window, *files = args.take + [""] * (2 - len(args.take))
        if mode not in ("reference", "zoned", "pleasing") or not window.isdigit() or not files:
            parser.error("--take needs reference, zoned or pleasing, a patch size in % and at least one CSV file")
        count = take(mode, int(window), [Path(f) for f in files], WHITE, args.scale)
        print(f"took {count} readings of {mode} into {WHITE.name}")
    tables = extract(args.dell) if args.dell else read_tables(args.tables) if args.tables else {}
    args.out.mkdir(parents=True, exist_ok=True)
    drawn = charts(tables, args.dell_name)
    for name, svg in drawn.items():
        (args.out / f"{name}.svg").write_text(svg.document(), encoding="utf-8")
    print(f"wrote {len(drawn)} pictures to {args.out}" + ("" if tables else " (none of the firmware's tables: no file given)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
