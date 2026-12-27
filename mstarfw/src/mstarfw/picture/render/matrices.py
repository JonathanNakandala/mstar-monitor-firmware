"""Matrix tables with colour-coded differences between variants."""

from __future__ import annotations

from ..compare import Comparison, TableComparison, matrix_delta
from ..model import Matrix3
from .svg import esc


def _cell(v: float, delta: float | None = None, scale: float = 0.05) -> str:
    if delta is None:
        return f'<td class="n mono">{v:.4f}</td>'
    p = min(100, round(100 * abs(delta) / scale))
    colour = "var(--pos)" if delta > 0 else "var(--neg)"
    mark = "+" if delta > 0 else "-" if delta < 0 else ""
    return (f'<td class="n mono" style="background:color-mix(in srgb,var(--neutral) {100 - p}%,{colour} {p}%)" '
            f'title="difference {delta:+.4f}">{v:.4f}{"" if not mark else " " + mark}</td>')


def _grid(m: Matrix3, base: Matrix3 | None) -> str:
    d = matrix_delta(base, m) if base is not None else None
    rows = []
    for r, row in enumerate(m.rows()):
        rows.append("<tr>" + "".join(_cell(v, d[r][c] if d else None) for c, v in enumerate(row)) + "</tr>")
    return f"<table>{''.join(rows)}</table>"


def matrix_block(cmp: Comparison, row: TableComparison) -> str:
    t0 = row.variants[0].table
    assert isinstance(t0, Matrix3)
    interp = t0.interpretation
    near = f"nearest standard {esc(interp.get('nearest_standard', '?'))} (max deviation {interp.get('max_deviation', 0):.4f})" if interp else ""
    parts = [f"<h3 class='mono'>{esc(row.id)} <span class='tag'>{esc(t0.units)}</span></h3><p class='note'>{near}</p>"]
    for k, v in enumerate(row.variants):
        who = ", ".join(cmp.labels[m] for m in v.members)
        label = f"variant {chr(65 + k)}: {who}" + ("" if k == 0 else " (colour = difference from variant A; red negative, blue positive)")
        parts.append(f"<div><span class='tag'>{esc(label)}</span>{_grid(v.table, None if k == 0 else t0)}</div>")  # type: ignore[arg-type]
    if row.absent:
        parts.append(f"<p class='note'>Not found in: {esc(', '.join(cmp.labels[m] for m in row.absent))}.</p>")
    return "<div>" + "".join(parts) + "</div>"


def matrix_section(cmp: Comparison, family: str) -> str:
    rows = [r for r in cmp.family(family) if isinstance(r.variants[0].table, Matrix3)]
    if not rows:
        return "<p class='note'>No matrices of this family were found.</p>"
    differing = [r for r in rows if len(r.variants) > 1]
    same = [r for r in rows if len(r.variants) == 1]
    out = [f"<p class='note'>{len(rows)} matrices: {len(same)} identical in every firmware that has them, {len(differing)} with differing values.</p>"]
    out += [matrix_block(cmp, r) for r in differing]
    if same:
        head = "<tr><th>table</th><th>nearest standard</th><th>dev.</th><th>present in</th></tr>"
        trs = []
        for r in same:
            t = r.variants[0].table
            i = t.interpretation  # type: ignore[union-attr]
            trs.append(f"<tr><td class='mono'>{esc(r.id)}</td><td>{esc(i.get('nearest_standard', '-'))}</td>"
                       f"<td class='n'>{i.get('max_deviation', 0):.4f}</td><td>{esc(', '.join(cmp.labels[m] for m in r.present))}</td></tr>")
        out.append(f"<details open><summary>Identical matrices</summary><table>{head}{''.join(trs)}</table></details>")
    return "".join(out)
