"""CIE 1931 xy diagram of the primaries records with BT.709, DCI-P3 and BT.2020 triangles, plus a table of the numbers."""

from __future__ import annotations

from .. import references as ref
from ..compare import Comparison
from ..model import Primaries
from .curves import slot
from .svg import Axes, esc, svg

S = 540


def _poly(ax: Axes, pts, cls: str, style: str = "") -> str:
    d = "M" + " L".join(f"{ax.px(x):.1f},{ax.py(y):.1f}" for x, y in pts) + " Z"
    return f'<path class="{cls}" d="{d}" style="{style}"/>'


def cie_diagram(cmp: Comparison) -> str:
    ax = Axes(40, 14, S - 54, (S - 54) * 0.9 / 0.8 * 0.8, (0.0, 0.8), (0.0, 0.9))
    loc = ref.spectral_locus()
    body = [ax.frame([0, 0.2, 0.4, 0.6, 0.8], [0, 0.3, 0.6, 0.9], lambda v: f"{v:g}", xlabel="x", ylabel="y"),
            _poly(ax, [(x, y) for _, x, y in loc], "gl", "fill:none;stroke:var(--axis)")]
    for wl in (460, 480, 500, 520, 540, 560, 600, 700):
        _, x, y = next(p for p in loc if p[0] == wl)
        body.append(f'<text x="{ax.px(x) + (6 if wl >= 540 else -6):.0f}" y="{ax.py(y):.0f}" '
                    f'text-anchor="{"start" if wl >= 540 else "end"}">{wl}</text>')
    std_styles = {"BT.709": "4 3", "DCI-P3 (D65)": "8 3", "BT.2020": "2 2"}
    for k, (name, dash) in enumerate(std_styles.items()):
        body.append(_poly(ax, list(ref.PRIMARIES[name][:3]), "ref", f"stroke-dasharray:{dash}"))
        ly = ax.y + 14 + 15 * k
        body.append(f'<line class="ref" x1="{ax.x + ax.w - 150:.0f}" x2="{ax.x + ax.w - 120:.0f}" y1="{ly:.0f}" y2="{ly:.0f}" style="stroke-dasharray:{dash}"/>'
                    f'<text x="{ax.x + ax.w - 114:.0f}" y="{ly + 4:.0f}" class="lbl">{esc(name)}</text>')
    for k, f in enumerate(cmp.firmwares):
        if any(r.id == "gamut_panel" and f in r.present for r in cmp.rows):
            ly = ax.y + 70 + 15 * k
            body.append(f'<line class="ln" x1="{ax.x + ax.w - 150:.0f}" x2="{ax.x + ax.w - 120:.0f}" y1="{ly:.0f}" y2="{ly:.0f}" style="stroke:var(--s{slot(cmp, f)})"/>'
                        f'<text x="{ax.x + ax.w - 114:.0f}" y="{ly + 4:.0f}" class="lbl">{esc(cmp.labels[f])} panel</text>')
    seen: dict[tuple, list[str]] = {}
    for row in cmp.rows:
        if row.id == "gamut_panel":
            for v in row.variants:
                p = v.table
                if isinstance(p, Primaries):
                    seen[tuple(round(c, 5) for xy in p.points() for c in xy)] = v.members
                    for m in v.members:
                        body.append(_poly(ax, p.points()[:3], "ln", f"stroke:var(--s{slot(cmp, m)})").replace('class="ln"', f'class="ln" data-fws="{m}"'))
    body.append(f'<circle cx="{ax.px(0.3127):.1f}" cy="{ax.py(0.3290):.1f}" r="3" style="fill:var(--ink)"><title>D65 (0.3127, 0.3290)</title></circle>')
    return svg(S, int(ax.h) + 56, "".join(body), "CIE 1931 xy chromaticity diagram",
               "Spectral locus with BT.709, DCI-P3 and BT.2020 triangles and the firmware panel primaries.")


def primaries_table(cmp: Comparison) -> str:
    rows = []
    for row in cmp.family("primaries"):
        for v in row.variants:
            p = v.table
            if not isinstance(p, Primaries):
                continue
            name, dev = p.nearest()
            pts = p.points()
            area = ref.triangle_area(pts) / ref.triangle_area(list(ref.PRIMARIES["BT.709"][:3]))
            who = ", ".join(cmp.labels[m] for m in v.members)
            coords = " ".join(f"({x:.4f}, {y:.4f})" for x, y in pts)
            rows.append(f"<tr><td class='mono'>{esc(row.id)}</td><td>{esc(who)}</td><td class='mono'>{coords}</td><td>{esc(name)}</td>"
                        f"<td class='n'>{dev:.4f}</td><td class='n'>{area:.2f}</td></tr>")
    head = "<tr><th>table</th><th>firmwares</th><th>R, G, B, white (xy)</th><th>nearest standard</th><th>max xy gap</th><th>area / BT.709</th></tr>"
    return f"<table>{head}{''.join(rows)}</table>"
