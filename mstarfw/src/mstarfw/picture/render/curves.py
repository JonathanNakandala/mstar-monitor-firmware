"""Small-multiple curve charts: one figure per table, firmware lines, reference curve, deviation panel."""

from __future__ import annotations

from ..compare import Comparison, TableComparison, best_reference
from ..model import Curve1D
from .svg import Axes, esc, nice_range, svg

W, H = 330, 250


def slot(cmp: Comparison, fw: str) -> int:
    return cmp.firmwares.index(fw) % 8 + 1


def _line(ax: Axes, xs, ys, cls: str, style: str, fws: list[str], tip: str) -> str:
    return (f'<path class="ln {cls}" d="{ax.path(xs, ys)}" style="{style}" data-fws="{" ".join(fws)}">'
            f"<title>{esc(tip)}</title></path>")


def _lines(ax: Axes, cmp: Comparison, row: TableComparison, xs, valfn) -> str:
    """Identical in every present firmware: one neutral line. Otherwise per firmware, dashes interleaved so overlaps stay visible."""
    if len(row.variants) == 1:
        v = row.variants[0]
        names = ", ".join(cmp.labels[m] for m in v.members)
        return _line(ax, xs, valfn(v.table), "same", "", v.members, f"identical in {names}")
    out = []
    n = len(row.present)
    for k, v in enumerate(row.variants):
        for j, m in enumerate(v.members):
            dash = "" if n == 1 else f"stroke-dasharray:7 {7 * (len(v.members) - 1) + 3};stroke-dashoffset:{-7 * j}"
            out.append(_line(ax, xs, valfn(v.table), "", f"stroke:var(--s{slot(cmp, m)});{dash}", [m],
                             f"{cmp.labels[m]} (variant {chr(65 + k)})"))
    return "".join(out)


def curve_figure(cmp: Comparison, row: TableComparison) -> str:
    t0 = row.variants[0].table
    assert isinstance(t0, Curve1D)
    xs = t0.xs()
    ymax = max(max(v.table.values) for v in row.variants)
    yr = (0.0, 1.0 if ymax <= 1.0 else ymax * 1.05)
    ax = Axes(36, 14, W - 46, 130, (xs[0], xs[-1]), yr)
    body = [f'<text class="ttl" x="4" y="10">{esc(row.id)}</text>', ax.frame([0, 0.5, 1], [0, 0.5, 1] if ymax <= 1 else [0, yr[1]],
                                                                          lambda v: f"{v:g}")]
    best = best_reference(t0)
    refs = t0.reference_values()
    if best:
        body.append(f'<path class="ref" d="{ax.path(xs, refs[best[0]])}"><title>reference: {esc(best[0])}</title></path>')
    body.append(_lines(ax, cmp, row, xs, lambda t: t.values))
    caption = f"<b>{esc(t0.title)}</b>"
    if best:
        dev = {n: max(abs(a - b) for a, b in zip(v.table.values, refs[best[0]])) for n, v in enumerate(row.variants)}
        body.append(_dev_panel(ax, cmp, row, xs, refs[best[0]]))
        caption += f"<br>dashed: {esc(best[0])}; max deviation " + ", ".join(f"{d:.2e}" for d in dev.values()) + " of full scale"
    else:
        caption += "<br>no standard reference applies"
    height = H if best else 168
    return f'<figure>{svg(W, height, "".join(body), f"{row.id} against input", f"Curve {row.id}")}<figcaption>{caption}{_status(cmp, row)}</figcaption></figure>'


def _dev_panel(ax: Axes, cmp, row, xs, ref) -> str:
    devs = [[a - b for a, b in zip(v.table.values, ref)] for v in row.variants]
    lo, hi = min(min(d) for d in devs), max(max(d) for d in devs)
    a, b, ticks = nice_range(lo, hi)
    d_ax = Axes(ax.x, 172, ax.w, 48, ax.xr, (a, b))
    out = [d_ax.frame([0, 0.5, 1], ticks, lambda v: f"{v:.0e}".replace("e-0", "e-").replace("e+0", "e+") if v else "0", lambda v: f"{v:g}", xlabel="", ylabel="table - reference")]
    for k, v in enumerate(row.variants):
        fws = v.members
        if len(row.variants) == 1:
            out.append(_line(d_ax, xs, devs[k], "same", "", fws, "deviation, identical in all"))
        else:
            for m in fws:
                out.append(_line(d_ax, xs, devs[k], "", f"stroke:var(--s{slot(cmp, m)})", [m], cmp.labels[m]))
    return "".join(out)


def _status(cmp: Comparison, row: TableComparison) -> str:
    n_all = len(cmp.firmwares)
    weak = sorted({v.table.source.confidence for v in row.variants} - {"exact"})
    if weak:
        return _status_core(cmp, row, n_all) + f'<br><span class="tag">finder confidence: {esc(", ".join(weak))}</span>'
    return _status_core(cmp, row, n_all)


def _status_core(cmp: Comparison, row: TableComparison, n_all: int) -> str:
    if row.status == "identical":
        return f'<br><span class="tag ok">identical in all {n_all}</span>'
    parts = []
    for k, v in enumerate(row.variants):
        parts.append(f"{chr(65 + k)}: " + ", ".join(cmp.labels[m] for m in v.members))
    miss = f"; missing in {', '.join(cmp.labels[m] for m in row.absent)}" if row.absent else ""
    tag = "differs" if len(row.variants) > 1 else "partial"
    return f'<br><span class="tag diff">{tag}</span> {esc("; ".join(parts) + miss)}'


def curve_section(cmp: Comparison, family: str) -> str:
    figs = [curve_figure(cmp, r) for r in cmp.family(family) if isinstance(r.variants[0].table, Curve1D)]
    return f'<div class="grid">{"".join(figs)}</div>' if figs else '<p class="note">No tables of this family were found.</p>'
