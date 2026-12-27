"""Overdrive grids as heatmaps: the drive applied on top of the current code, and the difference between variants."""

from __future__ import annotations

from ..compare import Comparison, TableComparison, overdrive_delta
from ..model import OverdriveGrid
from .svg import Axes, esc, svg

CELL = 9  # cell size in px; the rect width and height come from the heat-cell CSS in style.py


def _heat(rows: list[list[float]], vmax: float, title: str, diverging: bool = True) -> str:
    nr, nc = len(rows), len(rows[0])
    ax = Axes(40, 16, nc * CELL, nr * CELL, (0, nc), (0, nr))
    out = [f'<text x="4" y="10" class="ttl">{esc(title)}</text>']
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            p = min(20, round(20 * abs(v) / vmax)) if vmax else 0
            cls = f"{'d' if diverging else 's'}{'p' if v > 0 else 'n'}{p}"
            out.append(f'<rect x="{ax.px(c):.0f}" y="{ax.y + r * CELL:.0f}" class="{cls}"><title>{r},{c}: {v:+.0f}</title></rect>')
    out.append(f'<text x="{ax.x:.0f}" y="{ax.y + nr * CELL + 12:.0f}">current code index 0..{nc - 1} (x8)</text>')
    out.append(f'<text x="12" y="{ax.y + nr * CELL / 2:.0f}" transform="rotate(-90 12 {ax.y + nr * CELL / 2:.0f})" text-anchor="middle">previous index 0..{nr - 1}</text>')
    return svg(40 + nc * CELL + 10, 16 + nr * CELL + 20, "".join(out), title, "Overdrive heatmap; cell titles read previous index, current index: codes")


def _boost(g: OverdriveGrid) -> list[list[float]]:
    """Output code minus the current code (column index x 8): positive overshoots, negative undershoots."""
    return [[v * 255 - c * 8 for c, v in enumerate(row)] for row in g.rows()]


def overdrive_section(cmp: Comparison, row: TableComparison) -> str:
    out = ["<p class='note'>Colour = output code minus the code being driven to (current index x 8). Blue is overshoot (drive above target), "
           "red is undershoot, grey is none. Hover a cell for its value.</p>"]
    base = row.variants[0].table
    boosts = [_boost(v.table) for v in row.variants]  # type: ignore[arg-type]
    vmax = max(abs(x) for b in boosts for r in b for x in r) or 1.0
    figs = []
    for k, v in enumerate(row.variants):
        who = ", ".join(cmp.labels[m] for m in v.members)
        figs.append(f'<figure data-fws="{" ".join(v.members)}">{_heat(boosts[k], vmax, f"variant {chr(65 + k)}")}<figcaption>{esc(who)}</figcaption></figure>')
        if k:
            d = overdrive_delta(base, v.table)  # type: ignore[arg-type]
            dm = max(abs(x) for r in d for x in r) * 255 or 1.0
            figs.append(f"<figure>{_heat([[x * 255 for x in r] for r in d], dm, f'B minus A (max {dm:.0f} codes)')}<figcaption>difference</figcaption></figure>")
    out.append(f'<div class="grid">{"".join(figs)}</div>')
    if row.absent:
        out.append(f"<p class='note'>Not found in: {esc(', '.join(cmp.labels[m] for m in row.absent))}.</p>")
    return "".join(out)
