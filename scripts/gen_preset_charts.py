#!/usr/bin/env python3
"""Draw what the Dell UP2718Q's presets were read to do. Opens no device.

  poetry run python scripts/gen_preset_charts.py            draw the three pictures
  poetry run python scripts/gen_preset_charts.py --check    write nothing; exit 1 if one is out of date

docs/chip/images/white-points-measured.svg   the white of each colour temperature and of Movie
docs/chip/images/matrix-presets-measured.svg Game and Movie against Standard
docs/chip/images/colour-spaces-measured.svg  each Color Space preset against its standard
The readings are in calibration/tables/readings/stock-presets.json. Needs `poetry install --with calibration`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "mstarfw" / "src"), str(REPO / "calibration")]

import gen_matrix_charts as charts  # noqa: E402
import numpy as np  # noqa: E402
from liveloop.model import delta_e_itp  # noqa: E402

from mstarfw.picture.render.gamut_svg import white_picture  # noqa: E402

READINGS = REPO / "calibration/tables/readings/stock-presets.json"
IMAGES = REPO / "docs/chip/images"
D65, CINEMA = (0.3127, 0.3290), (0.314, 0.351)
REC709 = ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06))
# preset: red, green, blue and white of its standard, and the power of its curve
STANDARDS = {
    "sRGB": (REC709, D65, 2.2),
    "REC709": (REC709, D65, 2.4),
    "Adobe RGB": (((0.64, 0.33), (0.21, 0.71), (0.15, 0.06)), D65, 2.2),
    "DCI-P3": (((0.68, 0.32), (0.265, 0.69), (0.15, 0.06)), CINEMA, 2.6),
    "REC2020": (((0.708, 0.292), (0.17, 0.797), (0.131, 0.046)), D65, 2.4),
}


def xy(xyz) -> tuple[float, float]:
    return xyz[0] / sum(xyz), xyz[1] / sum(xyz)


def panel_light(data: dict, preset: str) -> np.ndarray:
    """One row for each patch: the light of the panel's red, green and blue, as shares of Standard's full level."""
    full = np.stack([data["presets"]["Standard"][c] for c in ("red", "green", "blue")], axis=1)
    return np.array([np.linalg.solve(full, data["presets"][preset][patch]) for patch in data["signal"]])


def signal_of(data: dict, light: np.ndarray) -> np.ndarray:
    """The signal value that gives this light in Standard, channel by channel, from Standard's own readings."""
    sent, read = np.array(list(data["signal"].values()), dtype=float), panel_light(data, "Standard")
    out = np.empty_like(light)
    for k in range(3):
        levels = sorted(set(sent[:, k]))
        shown = np.maximum.accumulate([max(read[sent[:, k] == v, k].mean(), 0) if v else 0 for v in levels])
        out[:, k] = np.interp(np.clip(light[:, k], 0, None) ** (1 / 2.2), shown ** (1 / 2.2), levels)
    return out


def fitted(into: np.ndarray, out: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The 3 x 3 matrix that best turns `into` into `out`, leaving out what is cut off at 0 or 1, and its predictions."""
    matrix = np.zeros((3, 3))
    for k in range(3):
        inside = (out[:, k] > 0.03) & (out[:, k] < 0.985)
        matrix[k] = np.linalg.lstsq(into[inside], out[inside, k], rcond=None)[0]
    return matrix, np.clip(into @ matrix.T, 0, 1)


def misses(data: dict, preset: str) -> dict[str, float]:
    """How far a matrix on signal values, and one on amounts of light, miss the readings (rms, in signal values)."""
    sent, light = np.array(list(data["signal"].values()), dtype=float), np.clip(panel_light(data, preset), 0, None)
    want = signal_of(data, light)
    on_light = signal_of(data, fitted(panel_light(data, "Standard"), light)[1])
    return {"signal": float(np.sqrt(((fitted(sent, want)[1] - want) ** 2).mean())), "light": float(np.sqrt(((on_light - want) ** 2).mean()))}


def wanted(preset: str, signal) -> np.ndarray:
    """X, Y, Z the preset's standard asks for, with full white at 1."""
    corners, white, power = STANDARDS[preset]
    return charts.rgb_to_xyz(corners, white) @ np.array(signal, dtype=float) ** power


def showable(data: dict, xyz: np.ndarray) -> np.ndarray:
    """Whether the panel's three colours can mix these, by their readings in Standard. 3 % below nothing is let through."""
    full = np.stack([data["presets"]["Standard"][c] for c in ("red", "green", "blue")], axis=1)
    share = np.linalg.solve(full, xyz.T).T
    return (share > -0.03 * share.max(axis=1, keepdims=True)).all(axis=1)


def space_scores(data: dict) -> dict[str, dict]:
    """Average and worst delta E ITP of greys and of the colours the panel can show, at the white level each preset gives."""
    out = {}
    signals = data["signal"] | data["more_signal"]
    for preset, read in data["spaces"].items():
        want = np.array([wanted(preset, signal) for signal in signals.values()]) * read["white"][1]
        error = delta_e_itp(np.array([read[patch] for patch in signals]), want)
        inside = showable(data, want)
        grey = np.array([len(set(signal)) == 1 for signal in signals.values()])
        out[preset] = {"greys": (error[grey].mean(), error[grey].max()), "colours": (error[~grey & inside].mean(), error[~grey & inside].max()), "left out": int((~inside).sum())}
    return out


def grey_power(data: dict, preset: str) -> float:
    """The power of the curve the greys follow, averaged over signals of 0.2 to 0.75."""
    read = data["spaces"][preset]
    signals = data["signal"] | data["more_signal"]
    return float(np.mean([np.log(read[n][1] / read["white"][1]) / np.log(signals[n][0]) for n in ("grey 0.2", "grey 0.35", "grey", "grey 0.75")]))


def space_picture(data: dict) -> str:
    s = charts.Svg(720, 1180, "Colours read in the Color Space presets against their standards")
    s.text(16, 24, "Ring: the colour the standard asks for. Dot: what was read (measured).", size=14)
    s.line(16, 44, 44, 44, charts.INK, 1.5)
    s.text(52, 49, "the preset's own corners, as read", size=13)
    s.line(330, 44, 358, 44, charts.BLUE, 1.5, "7 5")
    s.text(366, 49, "the standard", size=13)
    for k, (name, read) in enumerate(data["spaces"].items()):
        left, top = 62 + (k % 2) * 355, 92 + (k // 2) * 385
        x, y = charts.chart(s, left, top, 545)
        s.text(left, top - 10, name, size=16, weight="bold")
        charts.triangle(s, x, y, STANDARDS[name][0], charts.BLUE, 1.5, "7 5")
        charts.triangle(s, x, y, [xy(read[c]) for c in ("red", "green", "blue")], charts.INK)
        for patch, signal in data["signal"].items():
            if patch == "grey":
                continue
            shown = charts.TO_XYZ["sRGB"] @ (np.array(signal, dtype=float) / max(signal)) ** 2.2
            charts.move(s, x, y, charts.uv(wanted(name, signal)), charts.uv(read[patch]), charts.hex_of(shown), charts.INK, r=5)
    return s.document()


def preset_picture(data: dict) -> str:
    s = charts.Svg(720, 420, "Colours read in Dell's Game and Movie presets against Standard")
    s.text(16, 24, "Ring: read in Standard. Dot: the same signal read in the other preset. Arrows to scale (measured).", size=14)
    s.text(16, 44, "Triangle: the panel. Dell UP2718Q, one unit.", size=13, fill=charts.SOFT)
    standard = data["presets"]["Standard"]
    for k, name in enumerate(("Game", "Movie")):
        left = 62 + k * 355
        x, y = charts.chart(s, left, 78, 545)
        charts.triangle(s, x, y, [xy(standard[c]) for c in ("red", "green", "blue")], charts.FAINT, 1.5)
        s.text(left, 68, f"{name} preset", size=16, weight="bold")
        for patch, start in standard.items():
            signal = np.array(data["signal"][patch], dtype=float)
            shown = charts.TO_XYZ["sRGB"] @ (signal / signal.max()) ** 2.2
            charts.move(s, x, y, charts.uv(start), charts.uv(data["presets"][name][patch]), charts.hex_of(shown), charts.INK, r=5)
    return s.document()


def pictures(data: dict) -> dict[str, str]:
    whites = {name: xy(read["white"]) for name, read in data["temperatures"].items()} | {"Movie preset": xy(data["presets"]["Movie"]["white"])}
    return {"white-points-measured": white_picture(measured=whites), "matrix-presets-measured": preset_picture(data),
            "colour-spaces-measured": space_picture(data)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    late = 0
    for name, text in pictures(json.loads(READINGS.read_text(encoding="utf-8"))).items():
        path = IMAGES / f"{name}.svg"
        if args.check:
            late += not path.is_file() or path.read_text(encoding="utf-8") != text
        else:
            path.write_text(text, encoding="utf-8")
    print(f"{late} out of date" if args.check else f"wrote 3 pictures to {IMAGES.relative_to(REPO)}")
    return 1 if late else 0


if __name__ == "__main__":
    sys.exit(main())
