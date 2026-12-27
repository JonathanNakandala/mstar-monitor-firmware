"""The picture of the flash in a report: rows of equal size, read like lines of text, drawn as SVG without any script.

Every stretch is a link to its row in the table below, so the picture works with the keyboard and in a screen reader. Colour is
never the only sign: wide stretches carry their name, areas left out are hatched, and the table has everything.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mstarfw.image.report_page import Map, Piece

KINDS = {"start": "Start-up code", "program": "Main program", "part": "Parts that may be read", "closed": "Left out by mstarfw", "other": "Other", "empty": "Empty"}
_OF_EXTENT = {"boot": "start", "descriptor": "start", "application": "program", "resource": "part", "partition": "part", "opaque": "closed", "trailer": "other",
             "gap": "other", "free": "empty"}
WIDTH, LEFT, ROW, BAR, GAP = 1000, 90, 30, 24, 2
MOST_ROWS = 16
CHAR = 7.5  # width of a letter in a label, a little more than it is


def kind_of(extent: dict[str, Any]) -> str:
    """The key of `KINDS` for a stretch as `flashmap.extents` gives it."""
    return "other" if extent["part"] == "d000" else _OF_EXTENT[extent["kind"]]  # the end marker is closed to no one


def row_size(size: int) -> int:
    n = 1 << 14
    while size > n * MOST_ROWS:
        n *= 2
    return n


def _bytes(n: int) -> str:
    return f"{n >> 20} MiB" if n >= 1 << 20 else f"{n >> 10} KiB"


def _boxes(piece: Piece, per_row: int) -> list[tuple[float, int, float]]:
    """(x, row, width) for each row that the stretch touches."""
    out, at, end, scale = [], piece.start, piece.start + piece.size, (WIDTH - LEFT) / per_row
    while at < end:
        row = at // per_row
        stop = min(end, (row + 1) * per_row)
        out.append((LEFT + (at - row * per_row) * scale, row, (stop - at) * scale))
        at = stop
    return out


def draw(m: Map, anchors: str, esc: Callable[[object], str]) -> str:
    """The SVG and its legend. `anchors`: prefix of the ids of the table's rows, in the order of the pieces."""
    per_row = row_size(m.size)
    rows = max(1, -(-m.size // per_row))
    out = [f'<div class="wide" role="region" tabindex="0" aria-label="Map of the flash"><svg class="map" viewBox="0 0 {WIDTH} {rows * ROW}" role="group" '
           f'aria-label="Map of the flash. Each stretch links to its row in the table.">'
           '<defs><pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
           '<rect class="k-closed" width="8" height="8"/><rect class="hatch" width="3" height="8"/></pattern></defs>']
    out += [f'<text class="axis" x="{LEFT - 8}" y="{r * ROW + 17}" text-anchor="end">{r * per_row:#x}</text>' for r in range(rows)]
    for n, p in enumerate(m.pieces):
        said = esc(f"{p.name}: {KINDS[p.kind]}, {p.start:#x} to {p.start + p.size:#x}, {p.size:,} bytes")
        out.append(f'<a href="#{esc(anchors)}-{n}" aria-label="{said}"><title>{said}</title>')
        boxes = _boxes(p, per_row)
        fill = ' fill="url(#hatch)"' if p.kind == "closed" else f' class="k-{p.kind}"'
        out += [f'<rect{fill} x="{x:.1f}" y="{r * ROW}" width="{max(w - GAP, 1):.1f}" height="{BAR}" rx="2"/>' for x, r, w in boxes]
        x, r, w = max(boxes, key=lambda b: b[2], default=(0, 0, 0))
        if p.kind not in ("empty", "closed") and w > len(p.name) * CHAR + 14:
            out.append(f'<text class="label" x="{x + 7:.1f}" y="{r * ROW + 17}">{esc(p.name)}</text>')
        out.append("</a>")
    out.append("</svg></div>")
    used = [k for k in KINDS if any(p.kind == k for p in m.pieces)]
    out.append('<ul class="legend">' + "".join(f'<li><span class="swatch s-{k}"></span>{esc(KINDS[k])}</li>' for k in used) + "</ul>")
    out.append(f'<p class="small">One line is {_bytes(per_row)}. Click a stretch, or go to it with the Tab key and press Enter, to jump to its row in the table. '
               'Small closed places inside the start-up code and the main program are not drawn: the last section lists them.</p>')
    return "\n".join(out)
