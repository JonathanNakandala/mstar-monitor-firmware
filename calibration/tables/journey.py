"""Draws the error after each attempt of the calibration, as SVG. Reads files only; nothing is opened or sent.

    PYTHONPATH=calibration python -m tables.journey             # into docs/dell-up2718q/images
    PYTHONPATH=calibration python -m tables.journey --out OTHERFOLDER

The scores are in journey.json, with the run each comes from. The scores of the two results can be worked out again
from readings/ (see the tests), and so can those of Dell's two modes and of Reference before calibration (errormaps.py). The
recordings of the other attempts are not in the repository."""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import p3
from liveloop.colour import pq_nits
from liveloop.model import delta_e_itp
from liveloop.stock_path import StockPath

from .common import DARK
from .svg import BLUE, FAINT, GRID, INK, ORANGE, SOFT, Svg

DATA = Path(__file__).with_name("journey.json")
OUT = Path(__file__).resolve().parents[2] / "docs/dell-up2718q/images"
PASS = {"greys": (3, 5), "colours": (5, 10)}  # average, worst
LOW, HIGH = 0.5, 100.0  # the error scale, logarithmic
ROW, TOP = 38, 104
PANELS = {"greys": 272, "colours": 512}  # left edge of each
WIDE = 148
BAND = "#f3f3f3"


def rule(wire, XYZ) -> dict[str, tuple[int, float, float]]:
    """(patches, average, worst delta E ITP) of the greys and of the colours of 4.5 cd/m2 and more that the panel can show,
    up to the 330 cd/m2 of a steady backlight. `wire`: the signal of each patch."""
    wire, XYZ = np.asarray(wire, dtype=float), np.asarray(XYZ, dtype=float)
    wanted = np.array([p3.decode(tuple(w)) for w in wire])
    error = delta_e_itp(np.maximum(XYZ, 1e-3), wanted)
    grey, top = np.ptp(wire, axis=1) < 1e-9, pq_nits(wire).max(axis=1)
    counted = StockPath.load().reach(wanted, below=0.002, above=1.002) & (top >= DARK) & (top <= 330 * 1.01)
    return {name: (int(g.sum()), float(error[g].mean()), float(error[g].max()))
            for name, g in (("greys", grey & counted), ("colours", ~grey & counted))}


def check(row: dict) -> None:
    for name in PASS:
        patches, average, worst = row[name]
        if not (patches > 0 and 0 < average <= worst <= HIGH and average >= LOW):
            raise ValueError(f"{row['label']}: {name} {row[name]} is not (patches, average, worst) inside the scale")
    if not (row["label"] and row["run"] and row["date"] and row["colour_set"]):
        raise ValueError(f"{row}: a score needs a label, a run, a date and a set of colours")


def load(path: Path = DATA) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for row in [data["vivid"], *data["reference"], *data["zoned"]]:
        check(row)
    return data


def picture(rows: list[dict], name: str) -> Svg:
    s = Svg(760, TOP + ROW * len(rows) + 92, f"{name}: average and worst error of greys and colours after each attempt, in order")
    bottom = TOP + ROW * len(rows)

    def x(panel, value):
        return PANELS[panel] + WIDE * math.log(value / LOW) / math.log(HIGH / LOW)

    s.text(10, 24, f"{name}: error after each attempt", size=17, weight="bold")
    s.circle(16, 46, 5, BLUE)
    s.text(27, 51, "average", size=13)
    s.line(96, 40, 96, 52, INK, 3)
    s.text(105, 51, "worst", size=13)
    s.line(166, 38, 166, 54, ORANGE, 1.5, "5 3")
    s.text(175, 51, "pass marks (average, worst)", size=13)
    s.text(750, 51, "delta E ITP, lower is better, log scale", size=13, fill=SOFT, anchor="end")
    for i in range(1, len(rows), 2):
        s.rect(4, TOP + i * ROW, 752, ROW, BAND)
    for panel, left in PANELS.items():
        s.text(left, 78, "Greys" if panel == "greys" else "Colours", size=15, weight="bold")
        for value in (1, 3, 10, 30, 100):
            s.line(x(panel, value), TOP, x(panel, value), bottom, GRID)
            s.text(x(panel, value), TOP - 7, str(value), size=12, fill=SOFT, anchor="middle")
            s.text(x(panel, value), bottom + 16, str(value), size=12, fill=SOFT, anchor="middle")
        for value in PASS[panel]:
            s.line(x(panel, value), TOP, x(panel, value), bottom, ORANGE, 1.5, "5 3")
        s.text(left + WIDE + 84, 78, "average / worst", size=12, fill=SOFT, anchor="end")
    for i, row in enumerate(rows):
        y = TOP + i * ROW + ROW / 2
        label = f"{i + 1}. {row['label']}"
        s.text(10, y - 3, label, size=13, weight="bold" if i == len(rows) - 1 else "normal")
        note = f"did not help: {row['note']}" if row["no_help"] else row["note"]
        if note:
            s.text(24, y + 12, note, size=11, fill=INK if row["no_help"] else SOFT, weight="bold" if row["no_help"] else "normal")
        for panel, left in PANELS.items():
            patches, average, worst = row[panel]
            s.line(x(panel, average), y - 4, x(panel, worst), y - 4, SOFT, 1.5)
            s.line(x(panel, worst), y - 11, x(panel, worst), y + 3, INK, 3)
            s.circle(x(panel, average), y - 4, 5, BLUE)
            s.text(left + WIDE + 84, y - 1, f"{average:.1f} / {worst:.1f}", size=13, anchor="end")
            s.text(left + WIDE + 84, y + 13, f"of {patches}, set {row['colour_set']}", size=10, fill=SOFT, anchor="end")
    s.line(4, bottom, 756, bottom, FAINT)
    foot = ("Measured, one unit. Scored: patches of 4.5 cd/m2 and more that the panel can show.",
            "\"of 36\": patches in the score. Same set letter: same test colours (A+ is A and one more). \"new\": its own colours.",
            "Between different sets, small differences say little: compare rows of one set.")
    for k, line in enumerate(foot):
        s.text(10, bottom + 40 + 17 * k, line, size=12, fill=SOFT)
    return s


def pictures(data: dict) -> dict[str, str]:
    return {"calibration-journey": picture(data["reference"], "Reference (10 % patches)").document(),
            "calibration-journey-zoned": picture(data["zoned"], "Reference zoned (25 % patches)").document()}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tables.journey", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT)
    out = parser.parse_args(argv).out
    out.mkdir(parents=True, exist_ok=True)
    for name, text in pictures(load()).items():
        (out / f"{name}.svg").write_text(text, encoding="utf-8")
        print(out / f"{name}.svg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
