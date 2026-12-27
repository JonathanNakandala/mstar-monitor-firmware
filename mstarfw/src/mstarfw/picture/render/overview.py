"""Overview parts: firmware table, text summary of what differs, and the presence matrix (table x firmware)."""

from __future__ import annotations

from ..compare import Comparison, summary
from ..model import PictureSet
from .svg import esc


def firmware_table(sets: list[PictureSet], cmp: Comparison) -> str:
    head = "<tr><th>firmware</th><th>image</th><th>application SHA-256</th><th class='n'>tables found</th><th class='n'>not found</th></tr>"
    rows = []
    for i, s in enumerate(sets):
        f = s.firmware
        rows.append(f"<tr><td><span class='sw' style='--c:var(--s{i % 8 + 1})'></span> {esc(f.label)}</td><td class='mono'>{esc(f.image_name)}</td>"
                    f"<td class='mono'>{esc(f.application_sha256[:16])}...</td><td class='n'>{len(s.tables)}</td><td class='n'>{len(s.not_found)}</td></tr>")
    return f"<table>{head}{''.join(rows)}</table>"


def summary_list(cmp: Comparison) -> str:
    items = "".join(f"<li><span class='tag'>[{t}]</span> {esc(s)}</li>" for t, s in summary(cmp))
    return f"<ul class='sum'>{items}</ul>"


def presence_matrix(cmp: Comparison) -> str:
    """Letters name the variant (A = the first firmware's bytes); a dash is not found. Letters, not colour alone."""
    head = "<tr><th>table</th><th>family</th>" + "".join(f"<th>{esc(cmp.labels[f])}</th>" for f in cmp.firmwares) + "</tr>"
    rows = []
    for r in cmp.rows:
        cells = []
        for f in cmp.firmwares:
            k = r.variant_of(f)
            if k is None:
                cells.append("<td class='c miss' title='not found'>-</td>")
            else:
                cls = "diff" if len(r.variants) > 1 else "ok"
                cells.append(f"<td class='c {cls}' title='found at 0x{r.variants[k].table.source.offset:x}'>{chr(65 + k)}</td>")
        rows.append(f"<tr><td class='mono'>{esc(r.id)}</td><td>{esc(r.family)}</td>{''.join(cells)}</tr>")
    return f"<details><summary>All {len(cmp.rows)} tables, one row each</summary><table>{head}{''.join(rows)}</table></details>"


def not_found_table(sets: list[PictureSet]) -> str:
    reasons: dict[str, dict[str, str]] = {}
    for s in sets:
        for k, why in s.not_found.items():
            reasons.setdefault(k, {})[s.firmware.label] = why
    head = "<tr><th>table</th><th>not found in</th></tr>"
    rows = "".join(f"<tr><td class='mono'>{esc(k)}</td><td>{esc(', '.join(v))}</td></tr>" for k, v in sorted(reasons.items()))
    return f"<details><summary>Not found, by table ({len(reasons)})</summary><table>{head}{rows}</table></details>"
