"""Draws how bright a white patch gets by its size, per HDR mode, as SVG. Reads files only; nothing is opened or sent.

    PYTHONPATH=calibration python -m tables.windows            # into docs/dell-up2718q/images
    PYTHONPATH=calibration python -m tables.windows --check    # write nothing; exit 1 if the picture is out of date

The readings are in readings/window-sizes.json. A line joins only readings of one run, one mode and one signal."""

import argparse
import json
import sys
from pathlib import Path

from .svg import BLUE, GRID, ORANGE, SOFT, Svg, axes

READINGS = Path(__file__).with_name("readings")
DATA = READINGS / "window-sizes.json"
OUT = Path(__file__).resolve().parents[2] / "docs/dell-up2718q/images/brightness-by-size.svg"
SIZES = (1, 2, 4, 10, 25, 50, 100)
TOP_LIGHT = 1200
CORRECTED = "look Lively, with its curve and first matrix"
# One small chart each: mode, title, then its series as (signal, state or None for the only one, colour).
PANELS = (
    ("normal", "HDR Normal, as sold", (("maximum", None, BLUE),)),
    ("vivid", "HDR Vivid, as sold", (("maximum", None, BLUE),)),
    ("zoned", "Reference zoned", ((4000, "stored calibration", BLUE),)),
    ("reference", "Reference", ((4000, "stored calibration", BLUE),)),
    ("pleasing", "Pleasing", ((600, CORRECTED, ORANGE), (4000, "look Lively, stored calibration", BLUE))),
)
LIMIT = {"zoned": 850}  # cd/m2, a setting of the mode (docs/dell-up2718q/hdr-modes.md)


def load(path: Path = DATA) -> list[dict]:
    series = json.loads(path.read_text(encoding="utf-8"))["series"]
    for s in series:
        sizes = [p[0] for p in s["points"]]
        if sizes != sorted(set(sizes)) or not set(sizes) <= set(SIZES):
            raise ValueError(f"{s['mode']}, signal {s['signal']}: patch sizes out of order or unknown: {sizes}")
        if not all(0 < light < TOP_LIGHT for _, light in s["points"]):
            raise ValueError(f"{s['mode']}, signal {s['signal']}: a reading does not fit the chart")
    return series


def one(series: list[dict], mode: str, signal, state: str | None) -> dict:
    found = [s for s in series if s["mode"] == mode and s["signal"] == signal and state in (None, s["state"])]
    if len(found) != 1:
        raise ValueError(f"{mode}, signal {signal}: {len(found)} series fit, one is needed")
    return found[0]


def panel(s: Svg, left: float, top: float, series: list[dict], mode: str, title: str, lines) -> None:
    x, y = axes(s, (left, top, 290, 170), (0.8, 125), (0, TOP_LIGHT), SIZES, (0, 400, 800, 1200), "", log=True)
    s.text(left, top - 14, title, size=15, weight="bold")
    if mode in LIMIT:
        s.line(left, y(LIMIT[mode]), left + 290, y(LIMIT[mode]), SOFT, 1.5, "6 4")
        s.text(left + 5, y(LIMIT[mode]) - 6, f"meant limit: {LIMIT[mode]}", size=12, fill=SOFT)
    for signal, state, colour in lines:
        points = one(series, mode, signal, state)["points"]
        if len(points) > 1:
            s.path([(x(size), y(light)) for size, light in points], colour, 2)
        for size, light in points:
            s.circle(x(size), y(light), 4.5, colour, colour, 2)
            under = mode == "reference" or size == SIZES[-1] and (len(lines) == 1 or colour == ORANGE)  # two lines: one label each side
            if size == 50 and not under:  # beside the falling line
                s.text(x(size) + 7, y(light) - 5, f"{light:,.0f}", size=12)
            else:
                s.text(x(size), y(light) + (19 if under else -10), f"{light:,.0f}", size=12, anchor="middle")


def explanation(s: Svg, left: float, top: float) -> None:
    s.text(left, top - 14, "How to read it", size=15, weight="bold")
    rows = ((BLUE, "white as bright as was read in the mode:"), (None, "signal at its maximum in Normal and Vivid,"),
            (None, "4,000 in the other three"), (ORANGE, "a weaker white: 600, only in Pleasing"))
    for i, (colour, words) in enumerate(rows):
        y = top + 12 + 20 * i
        if colour:
            s.line(left, y - 4, left + 22, y - 4, colour, 3)
        s.text(left + 30, y, words, size=13)


def picture(series: list[dict]) -> str:
    s = Svg(720, 780, "Brightness of a white patch by its size in five HDR modes of the Dell UP2718Q, measured")
    s.text(16, 26, "White on black, cd/m2, by size of the patch in % of the screen (measured)", size=16, weight="bold")
    places = [(48 + 354 * (i % 2), 76 + 236 * (i // 2)) for i in range(6)]
    for (left, top), (mode, title, lines) in zip(places, PANELS, strict=False):
        panel(s, left, top, series, mode, title, lines)
    explanation(s, *places[5])
    s.line(16, 748, 704, 748, GRID)
    s.text(16, 768, "Compare the shape of the lines, not their height, between a blue and an orange one.", size=13, fill=SOFT)
    return s.document()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tables.windows", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 if the picture is out of date")
    args = parser.parse_args(argv)
    wanted = picture(load())
    if args.check:
        fresh = OUT.is_file() and OUT.read_text(encoding="utf-8") == wanted
        if not fresh:
            print(f"out of date: {OUT.name}; run `python -m tables.windows`")
        return 0 if fresh else 1
    OUT.write_text(wanted, encoding="utf-8")
    print(OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
