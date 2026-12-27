"""Flash map as a self-contained SVG (standard library only, no scripts, no external references)."""

from __future__ import annotations

from xml.sax.saxutils import escape

from mstarfw.image.flashmap import same_as_base

FILL = {"boot": "#8d8d8d", "descriptor": "#b9a46c", "application": "#3b7dd8", "resource": "#3aa55d", "partition": "#7fbf8e",
        "opaque": "#5a3d7a", "trailer": "#d9822b", "free": "#eeeeee", "gap": "#f4c7c3"}
W, LEFT, BAR_H, ROW = 960, 190, 34, 78


def _mib(n: int) -> str:
    return f"{n / (1 << 20):.2f} MiB" if n >= 1 << 20 else f"{n / 1024:.1f} KiB"


def render_svg(result: dict) -> str:
    imgs = result["images"]
    scale_to = max(i["size"] for i in imgs)
    px = (W - LEFT - 20) / scale_to
    height = 40 + ROW * len(imgs) + 50 + 18 * len(result["application_runs"])
    plural = "s" if len(imgs) > 1 else ""
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" font-family="sans-serif" font-size="12">',
         '<rect width="100%" height="100%" fill="#ffffff"/>',
         f'<text x="10" y="20" font-size="15" font-weight="bold">Flash map ({len(imgs)} image{plural}; common scale, full bar = {_mib(scale_to)})</text>']
    for n, im in enumerate(imgs):
        y = 40 + n * ROW
        o.append(f'<text x="10" y="{y + 20}">{escape(im["label"][:26])}</text><text x="10" y="{y + 36}" fill="#555">{_mib(im["size"])}</text>')
        for e in im["extents"]:
            x, w = LEFT + e["offset"] * px, max(e["length"] * px, 0.6)
            mark = same_as_base(result, e["part"], im["label"])
            stroke = ' stroke="#000" stroke-width="2.5"' if mark == "identical" else ' stroke="#fff" stroke-width="0.5"'
            tip = f'{e["name"]}: offset {e["offset"]:#x}, {e["length"]:,} B'
            if e["inflated"]:
                tip += f' (inflated {e["inflated"]:,} B, ratio {e["ratio"]:.2f})'
            if mark:
                tip += f", {mark} vs {imgs[0]['label']}"
            o.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{BAR_H}" fill="{FILL[e["kind"]]}"{stroke}><title>{escape(tip)}</title></rect>')
            if w > 34 and e["part"]:
                o.append(f'<text x="{x + 3:.1f}" y="{y + 21}" fill="#fff" font-size="10">{escape("app" if e["part"] == "application" else e["part"][:4])}</text>')
        t = im["totals"]
        extra = f', compressed parts {t["ratio"]:.1%} of inflated' if t["ratio"] else ""
        o.append(f'<text x="{LEFT}" y="{y + BAR_H + 14}" fill="#555">used {_mib(t["used"])}, free (0xFF) {_mib(t["free_erased"])}{extra}</text>')
    y = 40 + ROW * len(imgs)
    for r in result["application_runs"]:
        o.append(f'<text x="10" y="{y}">application {escape(r["a"])} vs {escape(r["b"])}: {r["shared_fraction_of_a"]:.1%} of {escape(r["a"])} / '
                 f'{r["shared_fraction_of_b"]:.1%} of {escape(r["b"])} in {r["run_count"]} shared runs (&gt;= {r["min_run"]} B)</text>')
        y += 18
    lx = 10
    for k, c in FILL.items():
        o.append(f'<rect x="{lx}" y="{y + 10}" width="12" height="12" fill="{c}"/><text x="{lx + 16}" y="{y + 20}">{k}</text>')
        lx += 90
    o.append(f'<rect x="{lx}" y="{y + 10}" width="12" height="12" fill="none" stroke="#000" stroke-width="2.5"/><text x="{lx + 16}" y="{y + 20}">identical to first image</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"
