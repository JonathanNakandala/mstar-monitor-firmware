"""Draws the pictures of the colour pages from the recorded readings, as SVG. Reads files only; nothing is opened or sent.

    PYTHONPATH=calibration python -m tables.figures                    # into docs/dell-up2718q/images (about 2 minutes)
    PYTHONPATH=calibration python -m tables.figures --out OTHERFOLDER

The pictures have their own light background, so that they read the same in a light and a dark page."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import p3
from liveloop import cube_axis
from liveloop.colour import pq_nits
from liveloop.stock_path import StockPath

from . import common, reference, zoned
from .svg import BLUE, FAINT, GRID, INK, ORANGE, SOFT, Svg, axes

OUT = Path(__file__).resolve().parents[2] / "docs/dell-up2718q/images"
# Average and worst delta E ITP of (greys, colours), all scored alike (docs/dell-up2718q/colour-table.md).
# The readings of the first two rows are in readings/hdr-modes.json, those of the third are not in the repository; the last is
# computed here.
RECORDED = (("Dell's HDR Normal", (20.8, 28.8), (28.9, 66.7)),
            ("Reference before calibration", (24.2, 47.6), (31.7, 63.4)),
            ("Matrix and curves", (2.3, 3.9), (2.8, 6.1)))


def stages(table: dict) -> Svg:
    rows = [*RECORDED, ("Matrix and 3D table", table["greys"][1:], table["colours"][1:])]
    s = Svg(720, 500, "Average and worst error of greys and colours for four set-ups")
    for panel, (name, column, pass_at) in enumerate((("Greys", 1, (3, 5)), ("Colours the panel can show", 2, (5, 10)))):
        top = 62 + panel * 220
        x = axes(s, (215, top, 430, 150), (0, 70), None, range(0, 71, 10), (), "")
        s.text(16, top - 14, name, size=17, weight="bold")
        for value in pass_at:  # first, so that the labels lie over them
            s.line(x(value), top, x(value), top + 150, ORANGE, 1.5, "6 4")
        for i, row in enumerate(rows):
            mean, worst = row[column]
            y = top + 19 + i * 37
            s.text(205, y + 5, row[0], anchor="end")
            s.rect(215, y - 9, x(mean) - 215, 18, BLUE)
            s.line(x(mean), y, x(worst), y, SOFT, 1.5)
            s.line(x(worst), y - 9, x(worst), y + 9, INK, 3)
            s.text(max(x(worst), x(pass_at[1])) + 8, y + 5, f"{mean:.1f} / {worst:.1f}")  # clear of the pass marks
        s.text(215, top + 186, f"error, delta E ITP (lower is better). Dashed: pass marks, average {pass_at[0]}, worst {pass_at[1]}",
               size=13, fill=SOFT)
    s.rect(16, 14, 26, 12, BLUE)
    s.text(48, 25, "bar: average")
    s.line(175, 12, 175, 28, INK, 3)
    s.text(185, 25, "tick: worst")
    return s


def uv(xyz) -> tuple[float, float]:
    x, y, z = xyz
    d = x + 15 * y + 3 * z
    return 4 * x / d, 9 * y / d


def chromaticity(check: list[dict]) -> Svg:
    panel = StockPath.load()
    plain = json.loads((common.READINGS / "model.json").read_text())["sets"][0]
    groups = (("Nothing corrected", plain["wire"], plain["XYZ"]),
              ("Matrix and 3D table", [r["asked"] for r in check], [r["XYZ"] for r in check]))
    s = Svg(720, 470, "Measured colours against their targets in the u'v' plane, without and with calibration")
    for k, (name, wire, xyz) in enumerate(groups):
        left = 62 + k * 355
        x, y = axes(s, (left, 92, 290, 319), (0.05, 0.55), (0.1, 0.65), (0.1, 0.2, 0.3, 0.4, 0.5), (0.1, 0.2, 0.3, 0.4, 0.5, 0.6),
                    "u'", "v'" if not k else "")
        s.text(left, 82, name, size=16, weight="bold")
        wanted = np.array([p3.decode(tuple(w)) for w in wire])
        bright = wanted[:, 1] >= common.DARK
        inside = panel.reach(wanted, below=0.002, above=1.002)
        for want, seen, can in zip(wanted[bright], np.array(xyz)[bright], inside[bright], strict=True):
            a, b = uv(want), uv(seen)
            s.line(x(a[0]), y(a[1]), x(b[0]), y(b[1]), INK, 1.5)
            if can:
                s.circle(x(a[0]), y(a[1]), 5, "none", INK, 1.5)
            else:
                s.rect(x(a[0]) - 5, y(a[1]) - 5, 10, 10, "none", INK)
            s.circle(x(b[0]), y(b[1]), 3, BLUE)
        s.text(left + 8, 401, f"{int(bright.sum())} readings", size=13, fill=SOFT)
    s.circle(22, 20, 5, "none", INK, 1.5)
    s.text(34, 25, "asked for")
    s.rect(130, 15, 10, 10, "none", INK)
    s.text(146, 25, "asked for, but the panel cannot show it")
    s.circle(470, 20, 4, BLUE)
    s.text(482, 25, "read")
    s.line(22, 46, 50, 46, INK, 1.5)
    s.text(58, 51, "how far off in colour. An error of brightness does not show here")
    return s


def by_brightness(check: list[dict]) -> Svg:
    asked, xyz, labels = common.scored(check)
    s = Svg(720, 420, "Error of each check reading against the brightness asked for, with matrix and 3D table")
    x, y = axes(s, (70, 56, 620, 300), (0.5, 1000), (0, 8), (0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000), range(0, 9, 2),
                "brightness asked for, cd/m2 (log scale)", "error, delta E ITP", log=True)
    left_out = 0
    for i, label in enumerate(labels):
        group, (_, error, _) = next(iter(reference.score(asked[i : i + 1], xyz[i : i + 1], [label]).items()))
        if group == "outside the panel":
            left_out += 1
            continue
        bright = max(p3.decode(tuple(asked[i]))[1], 0.5)
        if np.ptp(asked[i]) < 1e-9:
            s.rect(x(bright) - 5, y(min(error, 8)) - 5, 10, 10, ORANGE, INK)
        else:
            s.circle(x(bright), y(min(error, 8)), 4, BLUE)
    s.rect(70, 17, 10, 10, ORANGE, INK)
    s.text(88, 27, "greys")
    s.circle(165, 22, 4, BLUE)
    s.text(175, 27, "colours")
    s.text(270, 27, f"{left_out} colours the panel cannot show are left out", size=13, fill=SOFT)
    return s


def tables_built() -> dict[str, np.ndarray]:
    stock = common.identity(Path("/nonexistent"))[0]  # the grid without the order in the monitor, which no picture needs
    return {name: module.build(common.recorded(name)[0], stock)[0].offsets.reshape(17, 17, 17, 3)
            for name, module in (("reference", reference), ("zoned", zoned))}


def greys(tables: dict) -> Svg:
    s = Svg(720, 470, "Brightness the 3D table puts out for a grey, against the brightness that goes in")
    x, y = axes(s, (90, 56, 590, 350), (0, 100), (0, 100), range(0, 101, 20), range(0, 101, 20),
                "brightness going into the table, % of its scale", "brightness coming out, %")
    into = np.arange(17) / 16
    s.line(x(0), y(0), x(100), y(100), SOFT, 2, "7 5")
    for (name, offsets), colour, mark in zip(tables.items(), (BLUE, ORANGE), ("circle", "square"), strict=True):
        out = np.clip(into + offsets[:, 8, 8, 0], 0, 1)
        s.path([(x(100 * a), y(100 * b)) for a, b in zip(into, out, strict=True)], colour, 2.5)
        for a, b in zip(into, out, strict=True):
            s.circle(x(100 * a), y(100 * b), 4, colour) if mark == "circle" else s.rect(x(100 * a) - 4, y(100 * b) - 4, 8, 8, colour)
    s.line(90, 24, 120, 24, SOFT, 2, "7 5")
    s.text(126, 29, "Dell's table: out = in")
    s.circle(322, 24, 5, BLUE)
    s.text(334, 29, "Reference")
    s.rect(440, 19, 10, 10, ORANGE)
    s.text(456, 29, "Reference zoned")
    return s


def slice_of(offsets: np.ndarray, plane: int = 8) -> Svg:
    codes = cube_axis.samples(20000, 330)
    weight = cube_axis.weights(cube_axis.forward(pq_nits(codes)))
    used = np.asarray(weight.sum(axis=0)).ravel().reshape(17, 17, 17)[plane] > 0.5
    s = Svg(720, 700, "How far the calibrated table moves the grid points of one brightness level")
    x, y = axes(s, (90, 76, 570, 570), (0, 16), (0, 16), range(0, 17, 2), range(0, 17, 2),
                "second axis: blue difference (grid step; 8 is grey)", "third axis: red difference (grid step)", grid=False)
    for cb in range(17):
        for cr in range(17):
            if not used[cb, cr]:
                s.circle(x(cb), y(cr), 2, FAINT)
                continue
            _, dcb, dcr = offsets[plane, cb, cr] * 16
            s.circle(x(cb), y(cr), 4, "none", SOFT, 1.5)
            s.arrow(x(cb), y(cr), x(cb + dcb), y(cr + dcr), BLUE)
    s.circle(22, 22, 4, "none", SOFT, 1.5)
    s.text(34, 27, "where Dell's table leaves the point")
    s.arrow(300, 22, 334, 22, BLUE)
    s.text(342, 27, "where Reference sends it (drawn to scale)")
    s.circle(22, 46, 2, FAINT)
    s.text(34, 51, "dot only: hardly any colour comes near this point")
    s.text(442, 51, f"brightness level {plane} of 0 to 16", size=13, fill=SOFT)
    s.rect(x(8) - 7, y(8) - 7, 14, 14, "none", GRID)
    return s


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tables.figures", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT)
    out = parser.parse_args(argv).out
    out.mkdir(parents=True, exist_ok=True)
    check = common.recorded("reference")[1]
    asked, xyz, labels = common.scored(check)
    scores = reference.score(asked, xyz, labels)
    built = tables_built()
    for name, picture in (("colour-stages", stages(scores)), ("colour-chromaticity", chromaticity(check[common.NEAR_BLACK :])),
                          ("colour-error-by-brightness", by_brightness(check)), ("colour-table-greys", greys(built)),
                          ("colour-table-slice", slice_of(built["reference"]))):
        path = out / f"{name}.svg"
        path.write_text(picture.document(), encoding="utf-8")
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
