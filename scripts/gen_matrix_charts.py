#!/usr/bin/env python3
"""Draws the pictures of docs/chip/colour-matrices.md as SVG. Reads files only; no monitor or meter is opened.

    python scripts/gen_matrix_charts.py                                        # the pictures that need no firmware
    python scripts/gen_matrix_charts.py FILE_OR_FOLDER ... --label NAME ...    # also the pictures of firmware tables

A source is a firmware file of your own, or a folder that `mstarfw tables extract` wrote. A file is extracted with
that command into a temporary folder, which is removed afterwards. Needs numpy and scipy (the calibration extra)."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "calibration"), str(ROOT / "mstarfw/src")]

from liveloop.cie import D65, REC2020, rgb_to_xyz  # noqa: E402
from liveloop.solve import open_controls  # noqa: E402
from liveloop.stock_path import StockPath  # noqa: E402
from tables.svg import BLUE, FAINT, INK, ORANGE, SOFT, Svg, axes  # noqa: E402

OUT = ROOT / "docs/chip/images"
SRGB = ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060))
P3 = ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060))
TO_XYZ = {"sRGB": rgb_to_xyz(SRGB, D65), "P3": rgb_to_xyz(P3, D65), "BT.2020": rgb_to_xyz(REC2020, D65)}
SATURATION, GAIN, GAIN_ZONED = 1.3, 1.35, 1.8  # as calibration/tables/ builds its matrix
ORANGE_SIGNAL = (230, 120, 40)  # the worked example of docs/chip/colour-basics.md
# (name, sRGB signal as shares, label offset x, y)
CONTENT = (("orange (the example)", tuple(v / 255 for v in ORANGE_SIGNAL), -40, 26), ("red", (1, 0, 0), 4, 24),
           ("green", (0, 1, 0), -12, 26), ("blue", (0, 0, 1), 14, 6), ("yellow", (1, 1, 0), -18, 24),
           ("cyan", (0, 1, 1), 12, 5), ("magenta", (1, 0, 1), -62, -8), ("leaf", (0.45, 0.65, 0.25), -12, 24),
           ("white and greys", (1, 1, 1), 12, 5))
# linear shares of full light, for the pictures without a signal standard
PLAIN = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "yellow": (1, 1, 0), "cyan": (0, 1, 1),
         "magenta": (1, 0, 1), "orange": (1, 0.19, 0.02), "grey": (0.5, 0.5, 0.5)}
WIDE = {"red": (1, 0.1, 0.06), "orange": (1, 0.4, 0.04), "yellow": (0.9, 0.9, 0.08), "green": (0.18, 1, 0.14),
        "cyan": (0.2, 0.8, 1), "blue": (0.08, 0.1, 1), "magenta": (0.85, 0.15, 0.8), "white": (1, 1, 1)}


def uv(xyz) -> tuple[float, float]:
    x, y, z = xyz
    d = x + 15 * y + 3 * z
    return 4 * x / d, 9 * y / d


def xy_uv(point) -> tuple[float, float]:
    x, y = point
    return uv((x / y, 1.0, (1 - x - y) / y))


def conversion(source: str, panel: str) -> np.ndarray:
    """The matrix that turns linear light of `source` into linear light of `panel`, both with a D65 white."""
    return np.linalg.solve(TO_XYZ[panel], TO_XYZ[source])


def through(matrix, light) -> np.ndarray:
    """What a matrix stage passes on: amounts below nothing or above full are cut off."""
    return np.clip(np.asarray(matrix) @ np.asarray(light, dtype=float), 0, 1)


def worked_example() -> dict[str, np.ndarray]:
    light = (np.array(ORANGE_SIGNAL) / 255) ** 2.2
    mixed = through(conversion("sRGB", "P3"), light)
    return {"light": light, "mixed": mixed, "signal": mixed ** (1 / 2.2)}


def reference_matrices(model: StockPath | None = None) -> dict[str, np.ndarray]:
    """The matrices under the two Reference 3D tables, worked out as the calibration code does, and the two plain ones."""
    model = model or StockPath.load()
    plain = np.linalg.solve(model.panel_primaries(), TO_XYZ["BT.2020"])
    return {"textbook": conversion("BT.2020", "P3"), "plain": plain / plain.sum(axis=1).max(),
            "reference": open_controls(model, SATURATION, GAIN).matrix,
            "zoned": open_controls(model, SATURATION, GAIN_ZONED).matrix}


def hex_of(xyz) -> str:
    """A screen colour with the hue of `xyz`, as bright as it goes."""
    rgb = np.clip(np.linalg.solve(TO_XYZ["sRGB"], xyz), 0, None)
    rgb = rgb / max(rgb.max(), 1e-9)
    encoded = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
    return "#" + "".join(f"{round(255 * v):02x}" for v in encoded)


def triangle(s: Svg, x, y, primaries, stroke: str, width: float = 1.5, dash: str = "") -> None:
    corners = [xy_uv(p) for p in primaries]
    for a, b in zip(corners, corners[1:] + corners[:1], strict=True):
        s.line(x(a[0]), y(a[1]), x(b[0]), y(b[1]), stroke, width, dash)


def chart(s: Svg, left: float, top: float, scale: float, low: float = 0.1):
    """A u'v' chart with equal steps in both directions; `scale`: pixels for 1.0, `low`: the smallest v' shown."""
    return axes(s, (left, top, 0.53 * scale, (0.6 - low) * scale), (0.04, 0.57), (low, 0.6), (0.1, 0.2, 0.3, 0.4, 0.5),
                [v / 10 for v in range(round(low * 10), 7)], "u'", "v'")


def move(s: Svg, x, y, start, end, fill: str, colour: str = INK, longer: float = 1.0, r: float = 6) -> None:
    """Ring at `start`, arrow to `end`, a dot in the colour there."""
    tip = (start[0] + longer * (end[0] - start[0]), start[1] + longer * (end[1] - start[1]))
    if np.hypot(x(tip[0]) - x(start[0]), y(tip[1]) - y(start[1])) > r:
        s.circle(x(start[0]), y(start[1]), r, "none", SOFT, 1.5)
        a, b = np.array([x(start[0]), y(start[1])]), np.array([x(tip[0]), y(tip[1])])
        stop = b - (b - a) * (r - 1) / np.hypot(*(b - a))  # the head stays in front of the dot
        s.arrow(*a, *stop, colour)
    s.circle(x(tip[0]), y(tip[1]), r - 1, fill, INK, 1)


def moves() -> Svg:
    s = Svg(720, 720, "Colours of an sRGB picture on a Display P3 panel, without and with the colour matrix")
    x, y = chart(s, 78, 84, 1150)
    triangle(s, x, y, P3, INK)
    triangle(s, x, y, SRGB, BLUE, 1.5, "7 5")
    matrix = conversion("sRGB", "P3")
    for name, signal, dx, dy in CONTENT:
        light = np.array(signal, dtype=float) ** 2.2
        start, end = uv(TO_XYZ["P3"] @ light), uv(TO_XYZ["P3"] @ through(matrix, light))
        example = name.startswith("orange")
        move(s, x, y, start, end, hex_of(TO_XYZ["sRGB"] @ light), ORANGE if example else INK)
        s.text(x(end[0]) + dx, y(end[1]) + dy, name, size=13, weight="bold" if example else "normal")
    s.circle(22, 22, 6, "none", SOFT, 1.5)
    s.text(36, 27, "where it lands without the matrix")
    s.circle(310, 22, 5, FAINT, INK, 1)
    s.text(324, 27, "where the matrix puts it (as the signal means)")
    s.line(16, 48, 44, 48, INK, 1.5)
    s.text(52, 53, "triangle: what the panel (Display P3) can show")
    s.line(400, 48, 428, 48, BLUE, 1.5, "7 5")
    s.text(436, 53, "triangle: what sRGB can ask for")
    return s


def presets(label: str, matrices: dict[str, np.ndarray]) -> Svg:
    s = Svg(720, 420, f"What the preset matrices of {label} do to a set of colours")
    drawn = [(n, m) for n, m in matrices.items() if not np.allclose(m, np.eye(3), atol=1e-3)]
    same = [n for n, m in matrices.items() if np.allclose(m, np.eye(3), atol=1e-3)]
    for k, (name, matrix) in enumerate(drawn):
        left = 62 + k * 355
        x, y = chart(s, left, 78, 545)
        triangle(s, x, y, SRGB, FAINT, 1.5)
        s.text(left, 68, f"{name} preset", size=16, weight="bold")
        for light in PLAIN.values():
            xyz = TO_XYZ["sRGB"] @ np.array(light, dtype=float)
            out = through(matrix, np.array(light, dtype=float) ** (1 / 2.2)) ** 2.2
            move(s, x, y, uv(xyz), uv(TO_XYZ["sRGB"] @ out), hex_of(xyz), INK, longer=3, r=5)
    s.text(16, 24, f"{label}: preset matrices. Ring: a colour going in. Dot: what comes out. Arrows drawn 3 times longer.", size=14)
    tail = f"Not drawn, as it changes nothing: {', '.join(same)}." if same else ""
    s.text(16, 44, f"Worked on signal values (gamma 2.2), as readings of the Dell show. {tail}", size=13, fill=SOFT)
    return s


def onto_panel(record) -> np.ndarray:
    """A textbook matrix from sRGB to a panel of this primaries record (R, G, B, white as x, y)."""
    points = [tuple(record[i : i + 2]) for i in range(0, 8, 2)]
    return np.linalg.solve(rgb_to_xyz(points[:3], points[3]), TO_XYZ["sRGB"])


def panels(records: list[tuple[str, list[float]]]) -> Svg:
    rows = (len(records) + 1) // 2
    s = Svg(720, 70 + rows * 415, "The panel primaries stored in several firmwares, and what an sRGB matrix for each would do")
    s.text(16, 24, "Ring: sRGB numbers sent to this panel as they are. Dot: after a matrix worked out from the stored corners.", size=14)
    s.line(16, 44, 44, 44, INK, 1.5)
    s.text(52, 49, "panel as the firmware describes it", size=13)
    s.line(330, 44, 358, 44, BLUE, 1.5, "7 5")
    s.text(366, 49, "sRGB", size=13)
    for k, (name, record) in enumerate(records):
        left, top = 62 + (k % 2) * 355, 92 + (k // 2) * 415
        x, y = chart(s, left, top, 545, low=0.0)
        points = [tuple(record[i : i + 2]) for i in range(0, 8, 2)]
        panel_xyz = rgb_to_xyz(points[:3], points[3])
        triangle(s, x, y, points[:3], INK)
        triangle(s, x, y, SRGB, BLUE, 1.5, "7 5")
        s.text(left, top - 10, name, size=14, weight="bold")
        for light in PLAIN.values():
            move(s, x, y, uv(panel_xyz @ np.array(light, dtype=float)), uv(panel_xyz @ through(onto_panel(record), light)),
                 hex_of(TO_XYZ["sRGB"] @ np.array(light, dtype=float)), r=5)
    return s


def grid(s: Svg, left: float, top: float, name: str, note: str, matrix) -> None:
    s.text(left, top, name, size=16, weight="bold")
    s.text(left, top + 19, note, size=13, fill=SOFT)
    for c, channel in enumerate(("red in", "green in", "blue in")):
        s.text(left + 96 + c * 60, top + 44, channel, size=12, anchor="middle", fill=SOFT)
    s.text(left + 290, top + 44, "row sum", size=12, anchor="middle", fill=SOFT)
    for r, channel in enumerate(("red out", "green out", "blue out")):
        y = top + 52 + r * 36
        s.text(left, y + 22, channel, size=12, fill=SOFT)
        for c in range(3):
            value = round(float(matrix[r][c]), 2) + 0.0  # no "-0.00"
            at = left + 68 + c * 60
            colour, strength = BLUE if value >= 0 else ORANGE, min(abs(value) / 1.8, 1) * 0.6
            s.rect(at, y, 58, 34, "none", FAINT)
            s.parts.append(f'<rect x="{at:.1f}" y="{y:.1f}" width="58" height="34" fill="{colour}" '
                           f'fill-opacity="{strength:.2f}"/>')
            s.text(left + 96 + c * 60, y + 22, f"{value:.2f}", anchor="middle")
        s.text(left + 290, y + 22, f"{float(np.sum(matrix[r])):.2f}", anchor="middle")


def reference_numbers(m: dict[str, np.ndarray]) -> Svg:
    s = Svg(720, 460, "The colour matrices of the Reference modes next to two plain ones")
    s.text(16, 24, "Blue: adds light. Orange: takes light away. 1.00 on the diagonal and 0 elsewhere would change nothing.", size=14)
    grid(s, 20, 66, "Textbook", "BT.2020 signal to a Display P3 panel", m["textbook"])
    grid(s, 380, 66, "From this panel's readings", "panel primaries only, BT.2020 signal", m["plain"])
    grid(s, 20, 276, "Loaded in Reference", "the same, x 1.35, saturation x 1.3", m["reference"])
    grid(s, 380, 276, "Loaded in Reference zoned", "the same, x 1.8, saturation x 1.3", m["zoned"])
    return s


def reference_colours(m: dict[str, np.ndarray], model: StockPath | None = None) -> Svg:
    panel = (model or StockPath.load()).panel_primaries()
    s = Svg(720, 730, "BT.2020 colours on the Dell panel: without a matrix, with the plain one, and with the loaded one")
    x, y = chart(s, 78, 108, 1150)
    corners = [(c[0] / c.sum(), c[1] / c.sum()) for c in panel.T]
    triangle(s, x, y, corners, INK)
    triangle(s, x, y, REC2020, BLUE, 1.5, "7 5")
    for name, light in WIDE.items():
        light = np.array(light, dtype=float) * 0.35  # low, so that no matrix here is cut off at full
        want = TO_XYZ["BT.2020"] @ light
        start, end = uv(panel @ light), uv(panel @ through(m["plain"], light))
        move(s, x, y, start, end, hex_of(want))
        far = uv(panel @ through(m["reference"], light))
        s.rect(x(far[0]) - 4, y(far[1]) - 4, 8, 8, "none", ORANGE)
        s.text(x(end[0]) + 9, y(end[1]) - 7, name, size=13)
    s.circle(22, 22, 6, "none", SOFT, 1.5)
    s.text(36, 27, "BT.2020 numbers sent to the panel as they are")
    s.circle(400, 22, 5, FAINT, INK, 1)
    s.text(414, 27, "after the plain panel matrix")
    s.rect(18, 44, 8, 8, "none", ORANGE)
    s.text(36, 53, "after the loaded Reference matrix, taken alone (it adds saturation, see the text)")
    s.line(16, 74, 44, 74, INK, 1.5)
    s.text(52, 79, "triangle: the panel, from readings")
    s.line(400, 74, 428, 74, BLUE, 1.5, "7 5")
    s.text(436, 79, "triangle: BT.2020, the signal")
    return s


def extract(source: Path, scratch: Path, number: int) -> Path:
    """`source` if it is a folder of extracted tables, else what `mstarfw tables extract` makes of the file."""
    if source.is_dir():
        return source
    out = scratch / str(number)
    env = {**os.environ, "PYTHONPATH": ":".join(p for p in sys.path if p)}
    subprocess.run([sys.executable, "-m", "mstarfw.cli", "tables", "extract", str(source), "--out", str(out),
                    "--format", "json"], check=True, env=env)
    return out


def table(folder: Path, name: str) -> list[float] | None:
    path = folder / "tables" / f"{name}.json"
    return json.loads(path.read_text())["values"] if path.exists() else None


def from_firmware(folders: list[tuple[str, Path]]) -> dict[str, Svg]:
    """The pictures that the tables found in `folders` allow. A table that was not found gives no picture."""
    out: dict[str, Svg] = {}
    records: dict[tuple, list[str]] = {}
    for label, folder in folders:
        found = {name: table(folder, f"preset_matrix_{name.lower()}") for name in ("Standard", "Game", "Movie")}
        found = {name: np.array(v).reshape(3, 3) for name, v in found.items() if v}
        if found and "matrix-presets" not in out:
            out["matrix-presets"] = presets(label, found)
        record = table(folder, "gamut_panel")
        print(f"{label}: preset matrices {', '.join(found) or 'not found'}; panel record {'found' if record else 'not found'}")
        if record:
            records.setdefault(tuple(round(v, 4) for v in record), []).append(label)
    if records:
        out["matrix-panels"] = panels([(" and ".join(names), list(record)) for record, names in records.items()])
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sources", nargs="*", type=Path, help="firmware files or folders of extracted tables")
    parser.add_argument("--label", action="extend", nargs="+", default=[], help="names for the sources, in the same order")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    if args.label and len(args.label) != len(args.sources):
        parser.error("give one --label for each source, or none")
    args.out.mkdir(parents=True, exist_ok=True)
    matrices = reference_matrices()
    pictures = {"matrix-moves": moves(), "matrix-reference": reference_numbers(matrices),
                "matrix-reference-colours": reference_colours(matrices)}
    with tempfile.TemporaryDirectory() as scratch:
        names = args.label or [p.stem for p in args.sources]
        folders = [(name, extract(p, Path(scratch), i)) for i, (name, p) in enumerate(zip(names, args.sources, strict=True))]
        pictures |= from_firmware(folders)
    for name, picture in pictures.items():
        path = args.out / f"{name}.svg"
        path.write_text(picture.document(), encoding="utf-8")
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
