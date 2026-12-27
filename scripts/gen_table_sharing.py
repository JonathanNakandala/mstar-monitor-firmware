#!/usr/bin/env python3
"""Draw which picture tables the firmware files share. Opens no device.

  poetry run python scripts/gen_table_sharing.py             draw docs/monitors/images/table-sharing.svg
  poetry run python scripts/gen_table_sharing.py --check     write nothing; exit 1 if the picture is out of date

`table_sharing.json` holds one letter for each table and monitor: the same letter in a row means the same bytes. No table
and no hash is kept. To read firmware files again, all in one go:

  poetry run python scripts/gen_table_sharing.py --collect "Name=FILE" "Other name=FILE" ...

With `--out PICTURE` as well, only that picture is written: the kept data and the committed picture stay as they are.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from collections import Counter
from html import escape
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "scripts" / "table_sharing.json"
PICTURE = REPO / "docs" / "monitors" / "images" / "table-sharing.svg"
ROM = ("601_full", "601_limited", "709_full", "709_limited", "2020_full", "2020_limited")
# What a row is called, and the tables that must all be there and equal for two monitors to count as the same.
ROWS = [
    ("Video decoding, in the chip's form", [f"rom_csc_{n}" for n in ROM]),
    ("Video decoding, second set", [f"ycc_set_{n:02}" for n in range(15)]),
    ("Gamma 2.2 and sRGB", ["gamma_2.2", "gamma_srgb"]),
    ("Corners of sRGB and BT.2020", ["gamut_srgb", "gamut_bt2020"]),
    ("HDR: PQ curve", ["pq_eotf_mantissa", "pq_eotf_shift", "pq_segment_edges", "pq_segment_counts", "nits_to_pq"]),
    ("HDR: static tone curves", ["tone_hlg", "tone_log100", "tone_log316"]),
    ("Overdrive", ["overdrive_grid"]),
    ("Final table of Dell's HDR Vivid", ["vivid_post_lut"]),
    ("Backlight curve, Vivid", ["fald_vivid_output"]),
    ("Backlight curve, Normal", ["fald_normal_output"]),
    ("Panel's corner points", ["gamut_panel"]),
    ("Brightness curve, lift", ["dlc16_lift"]),
    ("Preset matrices, Game and Movie", ["preset_matrix_game", "preset_matrix_movie"]),
    ("Six-colour settings of presets", ["six_axis_game", "six_axis_movie", "six_axis_other"]),
]
SHARED, OTHER, NONE = "#cfe2fb", "#fbc9ae", "#f4f4f4"


def svg_module():
    spec = importlib.util.spec_from_file_location("sharing_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def letters(found: list[str | None]) -> list[str]:
    """A for the most common version, then B, C ... in order of place; '' where the table was not found."""
    counts = Counter(v for v in found if v is not None)
    order = sorted(counts, key=lambda v: (-counts[v], found.index(v)))
    return ["" if v is None else chr(ord("A") + order.index(v)) for v in found]


def flat(values) -> list:
    return [x for v in values for x in flat(v)] if isinstance(values, list) else [values]


def version(folder: Path, names: list[str]) -> str | None:
    """The values of the tables as one text. None if one is missing, or holds one value only, which is no real match."""
    out = []
    for name in names:
        path = folder / "tables" / f"{name}.json"
        if not path.is_file():
            return None
        values = json.loads(path.read_text(encoding="utf-8"))["values"]
        if isinstance(values, list) and len(set(map(str, flat(values)))) == 1:
            return None
        out.append(json.dumps(values))
    return "\n".join(out)


def collect(sources: list[str]) -> dict:
    sys.path.insert(0, str(REPO / "scripts"))
    import gen_support_tables as support

    names, versions = [], []
    for source in sources:
        name, _, file = source.partition("=")
        with tempfile.TemporaryDirectory() as tmp:
            code, _, said = support.mstarfw(["tables", "extract", file, "--out", f"{tmp}/x", "--format", "json"])
            if code:
                raise SystemExit(f"error: no tables read from {file}: {said.strip()}")
            versions.append([version(Path(tmp) / "x", tables) for _, tables in ROWS])
        names.append(name)
    return {"about": "Written by gen_table_sharing.py --collect. Same letter in a row: same bytes. Empty: not found by the tool.",
            "monitors": names, "rows": {row: letters([v[i] for v in versions]) for i, (row, _) in enumerate(ROWS)}}


def picture(data: dict) -> str:
    S = svg_module()
    left, top, cell, high = 236, 176, 42, 28
    names = data["monitors"]
    bottom = top + high * len(data["rows"])
    s = S.Svg(left + cell * len(names) + 62, bottom + 72, "Which picture tables the firmware files share")
    s.text(16, 28, "Which picture tables are the same", size=16, weight="bold")
    for k, name in enumerate(names):
        x, y = left + cell * k + cell / 2 + 5, top - 10
        s.parts.append(f'<text x="{x:.1f}" y="{y}" font-size="13" fill="{S.INK}" transform="rotate(-55 {x:.1f} {y})">{escape(name)}</text>')
    for j, (row, cells) in enumerate(data["rows"].items()):
        y = top + high * j
        s.text(left - 10, y + 19, row, size=13, anchor="end")
        for k, letter in enumerate(cells):
            x, shared = left + cell * k, letter == "A" and cells.count("A") > 1
            s.rect(x + 1, y + 1, cell - 2, high - 2, NONE if not letter else SHARED if shared else OTHER)
            s.text(x + cell / 2, y + 19, letter or "-", size=13, anchor="middle", fill=S.INK if letter else S.FAINT)
    x = 16
    for fill, words in ((SHARED, "the most common version"), (OTHER, "another version, or one monitor only"), (NONE, "not found by the tool")):
        s.rect(x, bottom + 14, 16, 16, fill)
        s.text(x + 24, bottom + 27, words, size=13)
        x += 60 + 6.6 * len(words)
    s.text(16, bottom + 56, "Same letter in one row: same bytes. Letters of different rows have nothing to do with each other.",
           size=13, fill=S.SOFT)
    return s.document()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare the picture with the committed one")
    parser.add_argument("--collect", nargs="+", metavar="NAME=FILE", help="read these firmware files again")
    parser.add_argument("--out", type=Path, metavar="PICTURE", help="write only this new SVG file, not the kept data")
    args = parser.parse_args(argv)
    if args.out:
        if args.check or args.out.exists():
            parser.error("--out does not go with --check" if args.check else f"{args.out} is already there")
        data = collect(args.collect) if args.collect else json.loads(DATA.read_text(encoding="utf-8"))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(picture(data), encoding="utf-8")
        print(f"wrote {args.out}")
        return 0
    if args.collect:
        DATA.write_text(json.dumps(collect(args.collect), indent=1) + "\n", encoding="utf-8")
    drawn = picture(json.loads(DATA.read_text(encoding="utf-8")))
    if args.check:
        same = PICTURE.is_file() and PICTURE.read_text(encoding="utf-8") == drawn
        print("up to date" if same else f"out of date: run {Path(__file__).name}")
        return 0 if same else 1
    PICTURE.parent.mkdir(parents=True, exist_ok=True)
    PICTURE.write_text(drawn, encoding="utf-8")
    print(f"wrote {PICTURE.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
