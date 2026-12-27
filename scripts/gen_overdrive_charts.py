#!/usr/bin/env python3
"""Draw the two overdrive charts from your own firmware files. Opens no device.

  poetry run python scripts/gen_overdrive_charts.py --dell FILE --other FILE [--out FOLDER]
  poetry run python scripts/gen_overdrive_charts.py --dell FILE --dell-name "My monitor" --other FILE --other-name "Another" --out charts

The table is read with `mstarfw tables extract` into a temporary folder, drawn and removed. The pictures show how far the
table drives past the target, in bands of colour and in three rows: they are not a copy of the table. They have their own
light background, so they read the same in a light and a dark page. Pillow draws them.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import gen_support_tables as support

REPO = Path(__file__).resolve().parents[1]
INK, MUTED, GRID, PAPER = "#191919", "#666666", "#dddddd", "#ffffff"
BLUE, ORANGE = "#257de0", "#f47230"
# bands of "drive minus target": blue pushes up, red pushes down, grey does little (a diverging pair)
BANDS = [(-200, "#9e1f21"), (-64, "#dc3c3d"), (-32, "#ef8a8a"), (-8, "#f8cccc"), (0, "#e8e8e8"), (8, "#cce3fd"), (32, "#84b9f3"),
         (64, "#257de0")]
LABELS = ["under -64", "-64 to -33", "-32 to -9", "-8 to -1", "0 to 7", "8 to 31", "32 to 63", "64 or more"]
ROWS = (("from black (0)", 0), ("from mid grey (128)", 16), ("from white (255)", 32))


def push(path: Path) -> dict[tuple[int, int], int]:
    """{(previous index, target index): drive minus target} of the overdrive table in a firmware file."""
    with tempfile.TemporaryDirectory() as tmp:
        code, _, said = support.mstarfw(["tables", "extract", str(path), "--out", f"{tmp}/x", "--only", "overdrive_grid", "--format", "csv"])
        found = Path(tmp) / "x" / "tables" / "overdrive_grid.csv"
        if code or not found.is_file():
            raise SystemExit(f"error: no overdrive table read from {path.name}: {said.strip()}")
        rows = [line.split(",") for line in found.read_text(encoding="utf-8").splitlines()[1:]]
    return {(int(r[0]), int(r[1])): int(r[4]) - int(r[3]) for r in rows}


def band(value: int) -> str:
    """The colour of the band that holds a value; each negative band ends below the next lower bound."""
    if value < -64:
        return BANDS[0][1]
    for low, high, colour in ((-64, -33, 1), (-32, -9, 2), (-8, -1, 3), (0, 7, 4), (8, 31, 5), (32, 63, 6)):
        if low <= value <= high:
            return BANDS[colour][1]
    return BANDS[7][1]


def text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], words: str, size: int = 15, colour: str = INK, anchor: str = "la") -> None:
    draw.text(xy, words, font=ImageFont.load_default(size), fill=colour, anchor=anchor)


def heat_map(tables: list[tuple[str, dict]]) -> Image.Image:
    cell, left, top = 9, 62, 56
    wide, high = 32 * cell, 33 * cell
    img = Image.new("RGB", (left + 2 * wide + 60, top + high + 130), PAPER)
    d = ImageDraw.Draw(img)
    text(d, (16, 10), "How far the table drives past the target, in steps of 0 to 255", 17)
    for n, (name, table) in enumerate(tables):
        x0 = left + n * (wide + 40)
        text(d, (x0, top - 22), name)
        for (previous, target), value in table.items():
            x, y = x0 + target * cell, top + previous * cell
            d.rectangle((x, y, x + cell - 1, y + cell - 1), fill=band(value))
        for code in (0, 128, 248):
            text(d, (x0 + code / 8 * cell + cell / 2, top + high + 5), str(code), 13, MUTED, "ma")
        text(d, (x0 + wide / 2, top + high + 24), "target level (new frame)", 14, MUTED, "ma")
    for previous, code in ((0, 0), (16, 128), (32, 255)):
        text(d, (left - 8, top + previous * cell + cell / 2), str(code), 13, MUTED, "rm")
    side = Image.new("RGB", (high, 22), PAPER)
    text(ImageDraw.Draw(side), (high / 2, 11), "level before (old frame)", 14, MUTED, "mm")
    img.paste(side.rotate(90, expand=True), (6, top))
    key_y = top + high + 56
    text(d, (left, key_y), "Blue: driven above the target.  Red: driven below it.", 14, MUTED)
    for n, ((_, colour), label) in enumerate(zip(BANDS, LABELS, strict=True)):
        x = left + n * 80
        d.rectangle((x, key_y + 26, x + 76, key_y + 40), fill=colour)
        text(d, (x + 38, key_y + 45), label, 13, INK, "ma")
    return img


def lines(tables: list[tuple[str, dict]]) -> Image.Image:
    wide, high, left, top, gap = 190, 260, 62, 84, 28
    img = Image.new("RGB", (left + 3 * wide + 2 * gap + 24, top + high + 62), PAPER)
    d = ImageDraw.Draw(img)
    text(d, (16, 10), "Drive minus target, for three starting levels", 17)
    for n, ((name, _), colour) in enumerate(zip(tables, (BLUE, ORANGE), strict=True)):
        x = 16 + n * 190
        d.line((x, 44, x + 24, 44), fill=colour, width=3)
        text(d, (x + 30, 44), name, 15, INK, "lm")

    def at(panel: int, target: int, value: float) -> tuple[float, float]:
        return left + panel * (wide + gap) + target / 248 * wide, top + (128 - value) / 256 * high

    for panel, (title, previous) in enumerate(ROWS):
        text(d, (at(panel, 0, 0)[0], top - 20), title, 14)
        for value in (-128, -64, 0, 64, 128):
            y = at(panel, 0, value)[1]
            d.line((at(panel, 0, 0)[0], y, at(panel, 248, 0)[0], y), fill=MUTED if value == 0 else GRID, width=1)
            if panel == 0:
                text(d, (left - 8, y), f"{value:+d}" if value else "0", 13, MUTED, "rm")
        for code in (0, 128, 248):
            text(d, (at(panel, code, 0)[0], top + high + 6), str(code), 13, MUTED, "ma")
        for (_, table), colour in zip(tables, (BLUE, ORANGE), strict=True):
            d.line([at(panel, t * 8, table[previous, t]) for t in range(32)], fill=colour, width=2, joint="curve")
    text(d, (left + (3 * wide + 2 * gap) / 2, top + high + 30), "target level (new frame)", 14, MUTED, "ma")
    return img


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dell", type=Path, required=True, help="the first firmware file: a Dell UP2718Q, or any other named with --dell-name")
    ap.add_argument("--dell-name", default="Dell UP2718Q")
    ap.add_argument("--other", type=Path, required=True, help="a firmware file with another table (the Samsung Odyssey G5)")
    ap.add_argument("--other-name", default="Samsung Odyssey G5")
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "chip" / "images")
    args = ap.parse_args(argv)
    tables = [(args.dell_name, push(args.dell)), (args.other_name, push(args.other))]
    args.out.mkdir(parents=True, exist_ok=True)
    for name, picture in (("overdrive-map.png", heat_map(tables)), ("overdrive-lines.png", lines(tables))):
        picture.convert("P", palette=Image.Palette.ADAPTIVE, colors=64).save(args.out / name, optimize=True)
        print(args.out / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
