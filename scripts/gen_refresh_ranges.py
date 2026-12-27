#!/usr/bin/env python3
"""Draw the refresh ranges and modes that each monitor's EDID states. Reads kept data only, no firmware file.

  poetry run python scripts/gen_refresh_ranges.py          draw docs/monitors/images/refresh-ranges.svg
  poetry run python scripts/gen_refresh_ranges.py --check  write nothing; exit 1 if the picture is out of date

The values are those of the first table on docs/monitors/edids.md: `monitor_tables.json`, read from the firmware files by
`monitor_edid.py`. One thin bar is one range that at least one variant of the EDID states; none is merged or left out.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "scripts" / "monitor_tables.json"
PICTURE = REPO / "docs" / "monitors" / "images" / "refresh-ranges.svg"
WIDTH, LEFT, RIGHT, TOP = 720, 268, 700, 116
LOW, HIGH, STEP = 20, 290, 30  # Hz: the axis, with a line every STEP from 30
LANE, BAR, GAP = 8, 5, 9  # height of one bar's lane, of the bar, and the space between two inputs
AQUA = "#00b894"


def svg_module():
    spec = importlib.util.spec_from_file_location("refresh_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = svg_module()
KINDS = (("range", S.BLUE), ("freesync", S.ORANGE), ("vrr", AQUA))


def spans(texts: list[str]) -> list[tuple[int, int]]:
    """'48 to 144 Hz' as (48, 144), lowest first; 'none' is left out, anything else stops the program."""
    found = []
    for text in texts:
        if text == "none":
            continue
        match = re.fullmatch(r"(\d+) to (\d+) Hz", text)
        if not match or not LOW <= int(match[1]) < int(match[2]) <= HIGH:
            raise SystemExit(f"error: not a refresh range the picture can show: {text!r}")
        found.append((int(match[1]), int(match[2])))
    return sorted(found)


def rate(text: str) -> int:
    match = re.fullmatch(r"\d+x\d+ at (\d+) Hz", text)
    if not match or not LOW <= int(match[1]) <= HIGH:
        raise SystemExit(f"error: not a mode the picture can show: {text!r}")
    return int(match[1])


def rows(data: dict) -> list[dict]:
    """One row per monitor and input; `input` is None for a monitor whose EDID was not found."""
    out = []
    for m in data["monitors"]:
        for e in m["measured"]["edid"]:
            out.append({"name": m["name"], "input": e["input"], "main": sorted({rate(t) for t in e["main"]}), "top": rate(e["top"]),
                        **{kind: spans(e[kind]) for kind, _ in KINDS}})
        if not m["measured"]["edid"]:
            out.append({"name": m["name"], "input": None})
    return out


def x(hz: float) -> float:
    return LEFT + (RIGHT - LEFT) * (hz - LOW) / (HIGH - LOW)


def height(row: dict) -> int:
    return 24 if row["input"] is None else 15 + LANE * max(sum(len(row[kind]) for kind, _ in KINDS), 1)


def diamond(s, cx: float, cy: float) -> None:
    s.parts.append(f'<polygon points="{cx:.1f},{cy - 6:.1f} {cx + 6:.1f},{cy:.1f} {cx:.1f},{cy + 6:.1f} {cx - 6:.1f},{cy:.1f}" '
                   f'fill="{S.INK}" stroke="{S.SURFACE}" stroke-width="1"/>')


def legend(s) -> None:
    s.text(16, 24, "Refresh rates stated in the EDIDs (what the firmware files hold, not a test of the panels)", size=15, weight="bold")
    for at, colour, words in ((16, S.BLUE, "range of the input"), (190, S.ORANGE, "FreeSync range"), (345, AQUA, "HDMI variable rate")):
        s.rect(at, 41, 24, BAR, colour)
        s.text(at + 31, 48, words, size=13)
    s.circle(28, 66, 4.5, S.SURFACE, S.INK, 1.5)
    s.text(47, 71, "main mode", size=13)
    diamond(s, 202, 66)
    s.text(221, 71, "fastest mode listed", size=13)
    s.text(376, 71, "Several bars of one colour: several variants", size=13)


def picture(data: dict) -> str:
    lines = rows(data)
    bottom = TOP + sum(height(r) + GAP for r in lines)
    s = S.Svg(WIDTH, bottom + 50, "Refresh ranges, FreeSync ranges, main and fastest modes stated in each monitor's EDIDs, per input")
    legend(s)
    ticks = range(30, HIGH, STEP)
    for hz in ticks:
        s.line(x(hz), TOP - 6, x(hz), bottom, S.GRID)
        for y in (TOP - 12, bottom + 17):
            s.text(x(hz), y, f"{hz}", size=13, anchor="middle", fill=S.SOFT)
    y, last = TOP, None
    for r in lines:
        if r["name"] != last:
            s.line(16, y - GAP / 2, RIGHT, y - GAP / 2, S.FAINT)
            s.text(16, y + 12, r["name"].replace(" Spectrum One,", ""), size=13, weight="bold")
            last = r["name"]
        if r["input"] is None:
            s.text(LEFT, y + 12, "not found: which EDID it uses is not known", size=13, fill=S.SOFT)
        else:
            s.text(LEFT - 12, y + 12, r["input"], size=13, anchor="end", fill=S.SOFT)
            lane = y + 15
            for kind, colour in KINDS:
                for low, high in r[kind]:
                    s.rect(x(low), lane, x(high) - x(low), BAR, colour)
                    lane += LANE
            for hz in r["main"]:
                s.circle(x(hz), y + 6, 4.5, S.SURFACE, S.INK, 1.5)
            if r["top"] in r["main"]:  # the same rate: the diamond inside the ring
                s.circle(x(r["top"]), y + 6, 7.5, S.SURFACE, S.INK, 1.5)
            diamond(s, x(r["top"]), y + 6)
        y += height(r) + GAP
    s.line(LEFT, bottom, RIGHT, bottom, S.FAINT)
    s.text((LEFT + RIGHT) / 2, bottom + 38, "pictures per second, Hz", size=13, anchor="middle")
    return s.document()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if the picture is out of date")
    args = ap.parse_args(argv)
    wanted = picture(json.loads(DATA.read_text(encoding="utf-8")))
    if args.check:
        fresh = PICTURE.is_file() and PICTURE.read_text(encoding="utf-8") == wanted
        if not fresh:
            print(f"out of date: {PICTURE.name}; run `poetry run python scripts/gen_refresh_ranges.py`")
        return 0 if fresh else 1
    PICTURE.write_text(wanted, encoding="utf-8")
    print(PICTURE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
