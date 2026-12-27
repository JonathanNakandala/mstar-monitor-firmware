"""The simulated window series against the measured Dell series. Offline, no hardware.

    PYTHONPATH=simulators poetry run python -m fald_sim.validate [OUT_DIR]

Writes `validation.tsv`, `validation.md` and `overlay.svg` into OUT_DIR (default:
`out/fald_sim/validate`). Measured numbers are read from the colorimeter files in
`readings/` beside this file (centre of a white window, i1Display Pro, "settled" = 3 s
after the window appears, "immediate" = the first 0.25 s). The model is the Python model with the
stock firmware tables (`private/aeon_main_app.bin`); the Rust `fald-sim` binary is
not used (it dims with identity curves and has no firmware tables).

Series: Vivid (Params blend 8, output curve 1) against `white-windows-vivid.csv` (contrast 75), Normal
(Params defaults) against `white-windows-normal.csv` (request 10000). Windows 1, 4, 10, 25, 50, 100 % have
measurements; 2 % and 5 % are simulated only (never measured).
"""

import csv
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import firmware, patterns
from .algorithm import block_stats
from .algorithms import NORMAL, VIVID
from .calibrate import FITTED
from .core import make_dimmer
from .optics import Optics, backlight

ROOT = firmware.ROOT
DATA = Path(__file__).with_name("readings")
OUT = ROOT / "out/fald_sim/validate"
WINDOWS = (1, 2, 4, 5, 10, 25, 50, 100)
FPS = 60  # one statistics-to-LED update per frame (model assumption)
IMMEDIATE_S = 0.25  # the meter's "immediate" read spans about this long
SERIES = {  # mode -> (file, label, params)
    "Vivid": ("white-windows-vivid.csv", "peak10000", VIVID),
    "Normal": ("white-windows-normal.csv", "peak10000", NORMAL),
}
OPTICS = {"default": Optics(), "fitted": FITTED}


@dataclass
class Row:
    mode: str
    window: int
    measured_settled: float | None
    measured_immediate: float | None
    model: dict  # optics name -> settled nits
    model_immediate: dict  # optics name -> mean nits over the first 0.25 s
    rise90_ms: float


def read_measured(path: Path, label: str) -> dict:
    """{window_pct: (settled Y, immediate Y)} from one meter file; {} if the file is absent."""
    if not path.exists():
        return {}
    out: dict = {}
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            if r["label"] == label:
                pair = out.setdefault(int(float(r["window_pct"])), [None, None])
                pair[0 if r["phase"] == "settled" else 1] = float(r["Y"])
    return {k: (v[0], v[1]) for k, v in out.items()}


def _centre(light: np.ndarray) -> float:
    h, w = light.shape
    return float(light[h // 2 - 2 : h // 2 + 2, w // 2 - 2 : w // 2 + 2].mean())


def simulate(window: int, params, fw, optics: Optics) -> tuple:
    """(settled nits, mean nits over the first IMMEDIATE_S after a black-to-window step,
    time to 90 % of settled in ms). The step starts from an all-black picture at steady state; the
    first update after the step shows the backlight of the previous (black) picture."""
    code = patterns.window(window)
    avg, peak = block_stats(code)
    dimmer = make_dimmer(params, fw)
    black = SimpleNamespace(avg=avg * 0, max=peak * 0)
    for _ in range(3):
        dimmer.frame(black)
    shown = SimpleNamespace(avg=avg, max=peak)
    settled = optics.peak * _centre(backlight(make_dimmer(params, fw).steady(code)[0], optics))
    # the backlight shows the previous update's duty: one frame of black first
    series = [optics.peak * _centre(backlight(dimmer.frame(black)[0], optics))]
    for _ in range(int(FPS * 6)):
        series.append(optics.peak * _centre(backlight(dimmer.frame(shown)[0], optics)))
    n = int(IMMEDIATE_S * FPS)
    immediate = float(np.mean(series[:n]))
    reached = [i for i, v in enumerate(series) if v >= 0.9 * series[-1]]
    return settled, immediate, (reached[0] if reached else len(series)) * 1000 / FPS


def build() -> list:
    fw = firmware.load()
    rows = []
    for mode, (name, label, params) in SERIES.items():
        measured = read_measured(DATA / name, label)
        for w in WINDOWS:
            sim = {k: simulate(w, params, fw, o) for k, o in OPTICS.items()}
            m = measured.get(w, (None, None))
            rows.append(Row(mode, w, m[0], m[1], {k: v[0] for k, v in sim.items()},
                            {k: v[1] for k, v in sim.items()}, sim["fitted"][2]))
    return rows


def _ratio(model, measured):
    return None if measured is None else model / measured


def table(rows) -> list:
    header = ["mode", "window_pct", "measured_nits", "model_fitted_nits", "fitted_over_measured",
              "model_default_nits", "default_over_measured", "measured_immediate_over_settled",
              "model_immediate_over_settled", "model_rise90_ms"]
    out = [header]
    for r in rows:
        mi = r.model_immediate["fitted"] / r.model["fitted"]
        mo = None if r.measured_settled is None else r.measured_immediate / r.measured_settled
        out.append([r.mode, r.window, r.measured_settled, round(r.model["fitted"], 1),
                    _ratio(r.model["fitted"], r.measured_settled), round(r.model["default"], 1),
                    _ratio(r.model["default"], r.measured_settled), mo, round(mi, 3),
                    r.rise90_ms])
    return out


def _fmt(v):
    if v is None:
        return "not measured"
    return f"{v:.2f}" if isinstance(v, float) and abs(v) < 20 else (f"{v:.0f}" if isinstance(v, float) else str(v))


def write_tsv(t, path: Path):
    with path.open("w") as f:
        for row in t:
            f.write("\t".join("" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
                              for v in row) + "\n")


def write_md(t, rows, path: Path):
    lines = ["# Model against measured, white window on black (centre, cd/m2)", "",
             "Measured: i1Display Pro, 3 s settled, `simulators/fald_sim/readings`. Model: "
             "stock firmware tables, Python model, fitted optics (and default optics). "
             "Ratio = model / measured. 2 % and 5 % have no measurement.", "",
             "| " + " | ".join(t[0]) + " |", "|" + "---|" * len(t[0])]
    lines += ["| " + " | ".join(_fmt(v) for v in row) + " |" for row in t[1:]]
    for mode in SERIES:
        got = [(r.model["fitted"], r.measured_settled) for r in rows
               if r.mode == mode and r.measured_settled]
        err = np.sqrt(np.mean([np.log(a / b) ** 2 for a, b in got])) if got else float("nan")
        lines.append(f"\nrms log error, fitted optics, {mode}: {err:.2f}")
    path.write_text("\n".join(lines) + "\n")


def write_svg(rows, path: Path):
    """Model (lines) against measured (dots) per window, log-free axes, one panel per mode."""
    w, h, pad = 420, 300, 40
    top = max(max(r.model["fitted"], r.measured_settled or 0) for r in rows) * 1.05
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{2 * w + 20}" height="{h + 30}" '
             f'font-family="sans-serif" font-size="11">']
    for p, mode in enumerate(SERIES):
        ox = p * (w + 20)
        sel = [r for r in rows if r.mode == mode]
        x = lambda win: ox + pad + (np.log10(win) / 2) * (w - pad - 10)  # noqa: E731
        y = lambda v: h - pad - v / top * (h - pad - 20)  # noqa: E731
        parts.append(f'<text x="{ox + pad}" y="14">{mode}: nits vs window %, line = model (fitted), '
                     f'dots = measured</text>')
        parts.append(f'<rect x="{ox + pad}" y="{y(top)}" width="{w - pad - 10}" '
                     f'height="{h - pad - y(top)}" fill="none" stroke="#888"/>')
        for win in (1, 10, 100):
            parts.append(f'<text x="{x(win) - 6}" y="{h - pad + 14}">{win}</text>')
        for v in range(0, int(top), 200):
            parts.append(f'<text x="{ox + 2}" y="{y(v) + 4}">{v}</text>')
        pts = " ".join(f"{x(r.window):.1f},{y(r.model['fitted']):.1f}" for r in sel)
        parts.append(f'<polyline points="{pts}" fill="none" stroke="#1b6ca8" stroke-width="2"/>')
        pts = " ".join(f"{x(r.window):.1f},{y(r.model['default']):.1f}" for r in sel)
        parts.append(f'<polyline points="{pts}" fill="none" stroke="#999" stroke-dasharray="4"/>')
        for r in sel:
            if r.measured_settled:
                parts.append(f'<circle cx="{x(r.window):.1f}" cy="{y(r.measured_settled):.1f}" '
                             f'r="4" fill="#c4452d"/>')
    parts.append("</svg>")
    path.write_text("\n".join(parts))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    out = Path(argv[0]) if argv else OUT
    out.mkdir(parents=True, exist_ok=True)
    rows = build()
    t = table(rows)
    write_tsv(t, out / "validation.tsv")
    write_md(t, rows, out / "validation.md")
    write_svg(rows, out / "overlay.svg")
    print((out / "validation.md").read_text())


if __name__ == "__main__":
    main()
