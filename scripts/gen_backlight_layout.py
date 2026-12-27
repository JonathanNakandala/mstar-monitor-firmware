#!/usr/bin/env python3
"""Draw the backlight zones of the Dell UP2718Q, the driver chip of each, and how a bright zone lifts its neighbours.

  poetry run python scripts/gen_backlight_layout.py          draw docs/chip/images/backlight-zones.svg
  poetry run python scripts/gen_backlight_layout.py --check  write nothing; exit 1 if the picture is out of date

The chips are in `backlight_layout.json`, which says where that comes from. The neighbours are worked out by the backlight
simulator's version of the firmware's spreading step, with the weights in the Dell's profile. Needs no firmware file.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "simulators"))
from fald_sim import profiles  # noqa: E402
from fald_sim.algorithm import spatial_blur  # noqa: E402

DATA = REPO / "scripts" / "backlight_layout.json"
TABLES = REPO / "scripts" / "monitor_tables.json"
PICTURE = REPO / "docs" / "chip" / "images" / "backlight-zones.svg"
LEFT, TOP, ZONE_W, ZONE_H = 33, 112, 27, 22.78  # a zone is 160 x 135 pixels
LOW_SHADE, HIGH_SHADE = "#cfe2fb", "#7fb2ef"  # outputs 1 to 8, outputs 9 to 16
FULL = 0xFF00
SPOT = (7, 5)  # columns and rows of the small grid; the lit zone is its middle


def svg_module():
    spec = importlib.util.spec_from_file_location("backlight_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = svg_module()


def load() -> tuple[dict, dict]:
    """The layout and the monitor's row in the comparison tables, checked against each other."""
    data = json.loads(DATA.read_text(encoding="utf-8"))
    row = next(m for m in json.loads(TABLES.read_text(encoding="utf-8"))["monitors"] if m["key"] == data["monitor"])
    zones = data["columns"] * data["rows"]
    if row["measured"]["fald"]["LED grid"] != f"{data['columns']}x{data['rows']} ({zones} zones)":
        raise SystemExit("error: the zone grid is not the one in the monitor tables")
    chips = re.match(r"(\d+) chips of (\d+) outputs", row["hand"]["led_driver"])
    if not chips or (int(chips[1]), int(chips[2])) != (data["columns"], data["outputs_per_chip"]):
        raise SystemExit("error: the driver chips are not those in the monitor tables")
    if len({z for z in assignment(data).values()}) != zones // (data["rows"] // 2):
        raise SystemExit("error: two groups of zones have the same chip and outputs")
    return data, row


def assignment(data: dict) -> dict[tuple[int, str], tuple[int, int, int]]:
    """(column, 'upper' or 'lower') to (chip, first output, last output)."""
    half, outputs = data["rows"] // 2, data["outputs_per_chip"]
    out = {}
    for column in range(1, data["columns"] + 1):
        chip = data["chip_of_first_column"] + column - 1
        first, last = data["upper_half_outputs"]["odd" if chip % 2 else "even"]
        if (first, last) not in ((1, half), (half + 1, outputs)):
            raise SystemExit("error: a half of a column does not have half of the chip's outputs")
        out[column, "upper"] = (chip, first, last)
        out[column, "lower"] = (chip, *((half + 1, outputs) if first == 1 else (1, half)))
    return out


def neighbours() -> np.ndarray:
    """The level of the zones around one fully lit zone after the spreading step, in % of that zone's."""
    params = profiles.load("dell_up2718q", "normal").params
    zones = np.zeros((16, 24), np.int64)
    zones[8, 12] = FULL
    spread = spatial_blur(zones, params.weights)
    across, down = SPOT[0] // 2, SPOT[1] // 2
    inside = spread[8 - down : 9 + down, 12 - across : 13 + across]
    if inside.sum() != spread.sum():
        raise SystemExit("error: the light of one zone reaches beyond the small grid")
    return 100 * inside / FULL


def blue(share: float) -> str:
    """White to blue; the root keeps the faint steps visible."""
    light, dark = (255, 255, 255), (37, 125, 224)
    part = (share / 100) ** 0.6
    return "#" + "".join(f"{round(a + (b - a) * part):02x}" for a, b in zip(light, dark, strict=True))


def grid(s, data: dict) -> float:
    s.text(16, 24, "The 384 zones of the Dell UP2718Q and the chips that light them (from code)", size=16, weight="bold")
    for at, colour, words in ((16, LOW_SHADE, "outputs 1 to 8 of the chip"), (232, HIGH_SHADE, "outputs 9 to 16 of the chip")):
        s.rect(at, 41, 22, 14, colour, S.FAINT)
        s.text(at + 30, 53, words, size=13)
    s.text(448, 53, "one small box: one zone", size=13)
    s.text(LEFT, 82, "driver chip, one for each column", size=13)
    half = data["rows"] // 2
    for (column, part), (chip, first, _) in assignment(data).items():
        left, y = LEFT + (column - 1) * ZONE_W, TOP + (0 if part == "upper" else half * ZONE_H)
        s.rect(left, y, ZONE_W, half * ZONE_H, LOW_SHADE if first == 1 else HIGH_SHADE)
        if part == "upper":
            s.text(left + ZONE_W / 2, TOP - 8, f"{chip}", size=13, anchor="middle")
    right, bottom = LEFT + data["columns"] * ZONE_W, TOP + data["rows"] * ZONE_H
    for row in range(data["rows"] + 1):
        s.line(LEFT, TOP + row * ZONE_H, right, TOP + row * ZONE_H, "#ffffff", 1.5)
    for column in range(data["columns"] + 1):
        s.line(LEFT + column * ZONE_W, TOP, LEFT + column * ZONE_W, bottom, "#ffffff", 1.5)
    s.rect(LEFT, TOP, right - LEFT, bottom - TOP, "none", S.INK)
    for row in (1, half, half + 1, data["rows"]):
        s.text(LEFT - 7, TOP + (row - 0.5) * ZONE_H + 5, f"{row}", size=13, anchor="end", fill=S.SOFT)
    s.text(LEFT, bottom + 20, "The picture as seen from the front. Not known: the make of the chips, and where they sit on the board.",
           size=13, fill=S.SOFT)
    return bottom


def spot(s, top: float) -> None:
    cell_w, cell_h = 48, 40.5
    s.text(16, top, "One zone fully lit, the rest black: what the zones around it get", size=16, weight="bold")
    levels = neighbours()
    for r, line in enumerate(levels):
        for c, share in enumerate(line):
            left, y = LEFT + c * cell_w, top + 18 + r * cell_h
            s.rect(left, y, cell_w, cell_h, blue(share), S.FAINT)
            s.text(left + cell_w / 2, y + cell_h / 2 + 5, f"{share:.0f}", size=14, anchor="middle",
                   fill="#ffffff" if share > 60 else S.INK, weight="bold" if share > 60 else "normal")
    words = ("Level of each zone, in % of the", "lit zone's, right after the", "firmware's spreading step.", "",
             "Calculated by the backlight", "simulator, not measured.", "Dell's output curve comes later",
             "and is not included, nor is the", "light that spreads by itself.")
    for i, line in enumerate(words):
        s.text(LEFT + SPOT[0] * cell_w + 24, top + 40 + 20 * i, line, size=14)


def picture() -> str:
    data, _ = load()
    s = S.Svg(720, 772, "The 24 by 16 backlight zones of the Dell UP2718Q with their driver chips, and the levels around one lit zone")
    spot(s, grid(s, data) + 66)
    return s.document()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if the picture is out of date")
    args = ap.parse_args(argv)
    wanted = picture()
    if args.check:
        fresh = PICTURE.is_file() and PICTURE.read_text(encoding="utf-8") == wanted
        if not fresh:
            print(f"out of date: {PICTURE.name}; run `poetry run python scripts/gen_backlight_layout.py`")
        return 0 if fresh else 1
    PICTURE.write_text(wanted, encoding="utf-8")
    print(PICTURE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
