"""The picture of all control codes against all monitors. `gen_control_codes.py` draws it together with its pages.

The data was checked by that script. A code or a monitor in the data is always in the picture, or the script stops.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LISTED = "#cfe2fb"
CELL_W, CELL_H, NAMES, HEAD = 24, 20, 200, 140


def svg_module():
    spec = importlib.util.spec_from_file_location("grid_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def state(monitor: dict, row: dict | None) -> str:
    """What is known about one code on one monitor: seen, emulator, code, set-only, no-answer or unchecked."""
    if row is None:  # the sweep asked all 256 codes; without a sweep, silence says nothing
        return "no-answer" if monitor["read_sweep"] else "unchecked"
    if "monitor" in (row["read"], row["set"]):
        return "seen"
    if row["read"] in ("emulator", "code"):
        return row["read"]
    if row["set"] in ("emulator", "code"):
        return "set-only"
    return "no-answer" if row["read"] == "none" else "unchecked"


def grid(monitors: dict[str, dict], listed: dict[str, set[str]]) -> dict[str, dict[str, tuple[bool, str]]]:
    """{code: {monitor: (advertised, state)}} for every code of every file."""
    rows = {stem: {c["code"]: c for c in d["code"]} for stem, d in monitors.items()}
    codes = sorted(set().union(*rows.values()))
    return {code: {stem: (code in listed[stem], state(d["monitor"], rows[stem].get(code))) for stem, d in monitors.items()} for code in codes}


def groups(cells: dict) -> list[tuple[str, list[str]]]:
    """Common codes first; in each further group the codes that most monitors have come first, those of one monitor last."""
    def having(code: str) -> int:
        return sum(on or what not in ("no-answer", "unchecked") for on, what in cells[code].values())

    def listing(code: str) -> int:
        return sum(on for on, _ in cells[code].values())

    everywhere = [c for c in cells if listing(c) == len(cells[c])]
    rest = sorted((c for c in cells if c not in everywhere), key=lambda c: (-having(c), c))
    return [("In every monitor's own list", everywhere),
            ("In some lists", [c for c in rest if c < "E0" and listing(c)]),
            ("In no list", [c for c in rest if c < "E0" and not listing(c)]),
            ("The maker's own: E0 and up", [c for c in rest if c >= "E0"])]


def picture(names: dict, monitors: dict[str, dict], listed: dict[str, set[str]]) -> str:
    S = svg_module()
    cells = grid(monitors, listed)
    parts = [g for g in groups(cells) if g[1]]
    # Two halves side by side: the break is between groups, where the halves come out most alike.
    tall = [28 + CELL_H * len(codes) for _, codes in parts]
    cut = min(range(1, len(parts)), key=lambda i: max(sum(tall[:i]), sum(tall[i:]))) if len(parts) > 1 else 1
    used = {what for row in cells.values() for _, what in row.values()}
    legend = [(True, "", "framed and shaded: in the monitor's own list"), (False, "seen", "read or set on a real monitor"),
              (False, "emulator", "gives a value in the emulator"), (False, "code", "read in the program only"),
              (False, "set-only", "no value when read, but can be set (emulator or code)"), (False, "no-answer", "asked in the emulator: no value"),
              (False, "unchecked", "not checked")]
    legend = [one for one in legend if not one[1] or one[1] in used]
    top = 72 + 23 * ((len(legend) + 1) // 2)
    foot = top + HEAD + max(sum(tall[:cut]), sum(tall[cut:]))
    wide = NAMES + CELL_W * len(monitors) + 8  # one half; more monitors make the picture wider
    s = S.Svg(max(2 * wide + 20, 760), foot + 44, f"{len(cells)} control codes on {len(monitors)} monitors")

    def mark(x: float, y: float, what: str) -> None:
        if what == "seen":
            s.parts.append(f'<path d="M{x} {y - 7}L{x + 7} {y}L{x} {y + 7}L{x - 7} {y}Z" fill="{S.INK}"/>')
        elif what == "emulator":
            s.circle(x, y, 4.5, "#257de0", S.INK, 1)
        elif what == "code":
            s.circle(x, y, 4.5, S.SURFACE, S.INK, 1.5)
        elif what == "set-only":
            s.parts.append(f'<path d="M{x} {y - 5}L{x + 6} {y + 5}H{x - 6}Z" fill="{S.SURFACE}" stroke="{S.INK}" stroke-width="1.5"/>')
        elif what == "no-answer":
            s.line(x - 4, y, x + 4, y, "#767676", 1.5)
        else:
            s.text(x, y + 5, "?", size=13, anchor="middle", fill=S.SOFT)

    def cell(x: float, y: float, on: bool, what: str) -> None:
        s.rect(x + 1.5, y + 1.5, CELL_W - 3, CELL_H - 3, LISTED if on else S.SURFACE, "#33618f" if on else S.GRID)
        mark(x + CELL_W / 2, y + CELL_H / 2, what)

    s.text(16, 28, f"{len(cells)} control codes on {len(monitors)} monitors", size=18, weight="600")
    s.text(16, 48, "In each group, codes that many monitors have come first, and those of a single monitor last.", size=13, fill=S.SOFT)
    for i, (on, what, words) in enumerate(legend):
        x, y = 16 + 372 * (i % 2), 62 + 23 * (i // 2)
        if on:
            s.rect(x + 1.5, y + 1.5, CELL_W - 3, CELL_H - 3, LISTED, "#33618f")
        else:
            mark(x + CELL_W / 2, y + CELL_H / 2, what)
        s.text(x + CELL_W + 6, y + 15, words, size=13)

    for half, shown in enumerate((parts[:cut], parts[cut:])):
        left = 16 + wide * half
        for i, d in enumerate(monitors.values()):
            short = re.sub(r" \(.*\)", "", d["monitor"]["name"])
            s.text(left + NAMES + CELL_W * (i + 0.5) + 5, top + HEAD - 6, short, size=13, turn=True)
        y = top + HEAD
        for title, codes in shown:
            s.text(left, y + 17, title, size=13, weight="600")
            y += 24
            for code in codes:
                usual = names[code]["name"] if code in names else "maker's own" if code >= "E0" else "no standard name"
                s.parts.append(f'<text x="{left}" y="{y + 15}" font-size="13" fill="{S.INK}" font-weight="600" '
                               f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">{code}</text>')
                usual = usual.split(" (")[0]
                s.text(left + 24, y + 15, usual, size=12, fill=S.SOFT)
                for i, (on, what) in enumerate(cells[code].values()):
                    cell(left + NAMES + CELL_W * i, y, on, what)
                y += CELL_H
            y += 4
    s.text(16, foot + 18, "Nothing here says that a code is safe to try, or that it means the same on two monitors.", size=13, weight="600")
    s.text(16, foot + 35, "What each code does on a monitor, and which ones do harm, is on that monitor's page.", size=13, fill=S.SOFT)
    return s.document()
