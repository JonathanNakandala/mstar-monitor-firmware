"""A slot in words, and its tables as files for a spreadsheet or a picture. Files only."""

import csv
from pathlib import Path

import numpy as np
from liveloop.cie import D65

from . import encode as enc
from .interpret import CHANNELS, FLAG_NAMES, NEAR_XY, Report, Slot, hardware_values, response
from .targets import WHITES

# -- text ---------------------------------------------------------------------------------------

def _pair(xy) -> str:
    return "n/a" if xy is None else f"({xy[0]:.4f}, {xy[1]:.4f})"


def _state(slot: Slot, name: str) -> str:
    return {None: "unknown", True: "on", False: "OFF"}[slot.enabled(name)]


def render(slot: Slot, report: Report) -> str:
    out = [f"== {slot.label}", "", "VERDICT (inferred)", f"  {report.verdict}"]
    if slot.same_as_other:
        out.append("  Warning: CAL1 and CAL2 read identically. One of them holds no record, and "
                   "these values may belong to the other.")
    out += [f"  Warning: {w}" for w in slot.warnings]

    out += ["", "STAGES"]
    if slot.flags is None:
        out.append("  On/off flags: NOT in this backup (messages do not return them). The values "
                   "below were read from the monitor's working memory.")
    else:
        out += [f"  {name}: {_state(slot, name)}" for name in FLAG_NAMES.values()]
        others = [i for i, f in enumerate(slot.flags) if f == 1 and i not in FLAG_NAMES]
        if others:
            out.append(f"  other flags set: {others} (six-axis, hue and similar blocks; meaning "
                       "partly open)")
    out.append(f"  uniformity grid: {slot.grid or 'not readable from this backup'}")
    out.append(f"  calibration date: {slot.date.text} [{slot.date.raw}]" if slot.date
               else "  calibration date: not in this backup")
    out.append(f"  brightness {report.brightness}, contrast {report.contrast} (stored values"
               + ("; in use only if their flags are on)" if slot.flags is None else ")"))

    m = report.matrix
    out += ["", "MATRIX (from the data; rows are panel R, G, B, columns are input R, G, B)"]
    out += ["  " + "  ".join(f"{v:8.4f}" for v in row) for row in m.values]
    out.append("  identity" if m.identity else "  all zero" if m.empty else "  not identity")
    out.append("  row sums " + ", ".join(f"{v:.4f}" for v in m.row_sums)
               + (": a row above 1 clips white" if max(m.row_sums) > 1.001 else
                  ": white does not clip"))
    if m.negative < 0:
        out.append(f"  negative coefficients down to {m.negative:.4f} (colours outside the "
                   "panel's gamut clip there)")
    p = report.panel
    out += ["", "WHAT THE MATRIX MAPS TO (inferred; depends on the panel values)",
            "  panel primaries " + " ".join(f"{c} {_pair(v)}" for c, v in
                                            zip(CHANNELS, p.primaries)),
            f"  panel white {_pair(p.white)}, gamma {p.gamma}", f"  source: {p.source}"]
    if m.mapped is None:
        out.append("  cannot be computed from this matrix")
    else:
        out += [f"  input {c} lands on {_pair(v)}" for c, v in zip(CHANNELS, m.mapped)]
        match = (f"matches {m.target}" if m.target_error <= NEAR_XY else
                 f"no standard matches; closest is {m.target}")
        out.append(f"  {match} (largest distance {m.target_error:.4f} in xy)")
        names = {"D65": D65, "DCI white": WHITES["dci-p3"]}
        near = min(names, key=lambda k: np.hypot(*np.subtract(m.mapped_white, names[k])))
        out.append(f"  white through the matrix alone {_pair(m.mapped_white)}; {near} is "
                   f"{_pair(names[near])}")

    out += ["", "CURVES (from the data)"]
    for name, c in report.curves.items():
        out.append(f"  {name} ({c.entries} entries per channel, full scale {c.scale}), "
                   f"stage {_state(slot, name)}")
        if c.identity:
            out.append("    identity")
        else:
            out.append(f"    closest shape: {c.nearest}; differs by rms {c.rms:.2%}, at most "
                       f"{c.max_error:.2%} (entry {c.max_at})"
                       + (f"; best power {c.power:.2f}" if c.power else ""))
            if c.rms > 0.02:
                out.append("    (no standard curve is really close)")
        out.append(f"    channels differ by up to {c.balance:.2%}")
        for channel, data in zip(CHANNELS, c.channels):
            out.append(f"    {channel}: {data.start} to {data.end}"
                       + (f", {data.falls} falling steps" if data.falls else ", never falls")
                       + (f", {data.over_scale} entries over full scale" if data.over_scale
                          else "")
                       + (f", black clipped for {data.flat_start} entries" if data.flat_start
                          else "")
                       + (f", flat at the top for {data.flat_end} entries" if data.flat_end
                          else "")
                       + (f", tops out at {data.end / c.scale:.1%}" if data.end < 0.999 * c.scale
                          else ""))

    g = report.grey
    out += ["", "WHOLE SLOT ON GREYS (inferred: stage order, interpolation, panel gamma "
            f"{p.gamma})"]
    out += [f"  code {code:3d}: drive R {v[0]:.4f}  G {v[1]:.4f}  B {v[2]:.4f}"
            for code, v in g.drive_at.items()]
    out.append(f"  tone response closest to {g.nearest} (rms {g.rms:.2%}, best power "
               f"{g.power:.2f})")
    out.append(f"  implied white {_pair(g.white_xy)}, {g.white_fraction:.1%} of the panel's "
               "maximum. A real calibration was built from the panel's true response, so treat "
               "this as rough.")
    return "\n".join(out)


def compare(a: Slot, b: Slot) -> str:
    out = [f"== difference: {a.label} against {b.label}"]
    for name in (*enc.TABLES, "matrix", "brightness", "contrast"):
        x, y = a.sections[name].astype(int), b.sections[name].astype(int)
        if np.array_equal(x, y):
            out.append(f"  {name}: identical")
        elif name in enc.TABLES:
            diff = np.abs(x - y)
            scale = enc.TABLES[name].scale
            out.append(f"  {name}: {int((diff > 0).sum())} of {diff.size} entries differ; largest "
                       + ", ".join(f"{c} {d / scale:.2%}" for c, d in
                                   zip(CHANNELS, diff.max(axis=1))))
        elif name == "matrix":
            out.append(f"  matrix: largest coefficient difference "
                       f"{np.abs(x - y).max() / enc.MATRIX_ONE:.4f}")
        else:
            out.append(f"  {name}: {int(x)} against {int(y)}")
    return "\n".join(out)


# -- export -------------------------------------------------------------------------------------

def write_csv(slot: Slot, directory: Path) -> list[Path]:
    """Raw codes per table, the matrix as numbers, and the grey drive."""
    directory.mkdir(parents=True, exist_ok=True)
    tables = {name: (["index", "r", "g", "b"],
                     [[i, *row] for i, row in enumerate(slot.sections[name].T.tolist())])
              for name in enc.TABLES}
    matrix = slot.sections["matrix"].reshape(3, 3) / enc.MATRIX_ONE
    tables["matrix"] = (["from_r", "from_g", "from_b"], matrix.tolist())
    codes = np.arange(256) / 255
    drive = response(slot.sections, np.tile(codes, (3, 1)), slot.enabled)
    tables["grey"] = (["code", "r", "g", "b"],
                      [[i, *row] for i, row in enumerate(drive.T.tolist())])
    paths = []
    for name, (header, rows) in tables.items():
        path = directory / f"{name}.csv"
        with path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)
        paths.append(path)
    return paths


def write_svg(slot: Slot, path: Path) -> None:
    """Four panels, no plotting library. Dash patterns back up the channel colours."""
    styles = (("R", "#e34948", ""), ("G", "#008300", ' stroke-dasharray="8 4"'),
              ("B", "#2a78d6", ' stroke-dasharray="2 3"'))
    codes = np.arange(256) / 255
    panels = [(f"{name} (stored)", hardware_values(name, slot.sections[name]))
              for name in enc.TABLES]
    panels.append(("whole slot, grey input to panel drive",
                   response(slot.sections, np.tile(codes, (3, 1)), slot.enabled)))
    size, ink, soft = 300, "#0b0b0b", "#c9c8c2"
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="720" height="760" '
           'font-family="sans-serif" font-size="12">',
           '<rect width="100%" height="100%" fill="#fcfcfb"/>',
           f'<text x="40" y="22" fill="{ink}" font-size="14">{slot.label}</text>']
    for i, (channel, colour, dash) in enumerate(styles):
        x = 40 + 60 * i
        out.append(f'<line x1="{x}" y1="38" x2="{x + 24}" y2="38" stroke="{colour}" '
                   f'stroke-width="2"{dash}/><text x="{x + 30}" y="42" fill="{ink}">'
                   f'{channel}</text>')
    out.append(f'<text x="240" y="42" fill="{ink}">thin grey: straight line; axes 0 to 1 of '
               'full scale</text>')
    for i, (title, values) in enumerate(panels):
        left, top = 40 + 350 * (i % 2), 75 + 345 * (i // 2)
        out.append(f'<text x="{left}" y="{top - 8}" fill="{ink}">{title}</text>')
        out.append(f'<rect x="{left}" y="{top}" width="{size}" height="{size}" fill="none" '
                   f'stroke="{soft}"/>')
        out.append(f'<line x1="{left}" y1="{top + size}" x2="{left + size}" y2="{top}" '
                   f'stroke="{soft}"/>')
        out.append(f'<text x="{left - 6}" y="{top + 10}" fill="{ink}" text-anchor="end">1</text>'
                   f'<text x="{left - 6}" y="{top + size}" fill="{ink}" text-anchor="end">0'
                   '</text>')
        x = np.linspace(0, 1, values.shape[1])
        for row, (_, colour, dash) in zip(np.clip(values, 0, 1), styles):
            points = " ".join(f"{left + size * a:.1f},{top + size * (1 - b):.1f}"
                              for a, b in zip(x, row))
            out.append(f'<polyline points="{points}" fill="none" stroke="{colour}" '
                       f'stroke-width="2"{dash}/>')
    path.write_text("\n".join([*out, "</svg>", ""]))
