"""Assemble the self-contained HTML report."""

from __future__ import annotations

from ..compare import Comparison, compare
from ..model import PictureSet
from . import cie, curves, matrices, overdrive, overview, style
from .svg import esc

SECTIONS = [
    ("gamma_encode", "Gamma presets (encode)", "Static scaler gamma tables. Each is an OETF-shaped curve (input code to 14-bit output). Dashed line: the nearest "
     "standard curve. Lower panel: table minus that curve, so a flat zero line means the table is the standard."),
    ("gamma_decode", "De-gamma presets (decode)", "The paired decode tables (input code to 16-bit linear). Compare with sRGB EOTF, power 2.2, BT.1886 (2.4) and 2.6."),
    ("hdr_curves", "HDR and tone curves", "PQ (ST 2084) as sampled into the 512-point HDR LUT 0, the HLG-like and log tone tables, LUT 1, and the nits-to-PQ table."),
    ("backlight", "Backlight (local dimming and DLC) curves", "Zone-backlight input and output curves and the 16-point DLC curves. These shape the backlight, not the pixels."),
    ("post_luts", "Post and select LUTs", "Per-channel select tables and the Vivid post LUT (14-bit)."),
]

HOW = """
<h2 id="how">How to compare picture modes with this report</h2>
<ul>
<li><b>Brightness, contrast, gamma presets.</b> Brightness and contrast are code in this firmware family, not tables [C]; the data that
 differs between picture modes is the gamma family. Pick the same preset (for example gamma 2.2) in each firmware and read the deviation panel: a
 line on zero means the firmware ships the textbook curve. Presets present in one firmware only (Dough has 1.8 and 2.0) show up as missing elsewhere.</li>
<li><b>HDR tone curves.</b> Read the PQ curve against ST 2084 and the HLG and log tone tables against their formulas. A residual near 1e-3 of full
 scale is the 1023/1024 scaling the firmware applies, not tuning [C].</li>
<li><b>Colour gamut.</b> The CIE diagram shows the panel primaries against BT.709, DCI-P3 and BT.2020. The matrix tables show the YCC-to-RGB
 conversions (BT.601, 709, 2020 in limited and full range) and the preset gain matrices; a coloured cell is a difference from variant A.</li>
<li><b>Presence matrix.</b> A letter is a variant (A is the first firmware's bytes), a dash means the finder did not locate the table, which is not
 proof of absence [I].</li>
</ul>
"""


def _bar(cmp: Comparison) -> str:
    boxes = "".join(f"<label><input type='checkbox' data-fw='{f}' checked><span class='sw' style='--c:var(--s{i % 8 + 1})'></span>{esc(cmp.labels[f])}</label>"
                    for i, f in enumerate(cmp.firmwares))
    return f"<div class='bar'><b>Firmwares</b>{boxes}<button id='theme' type='button'>Light / dark</button></div>"


def build_html(sets: list[PictureSet], title: str = "Picture-data comparison") -> str:
    if len(sets) > style.MAX_FIRMWARES:
        raise ValueError(f"at most {style.MAX_FIRMWARES} firmwares fit the palette; got {len(sets)}")
    ids = [s.firmware.id for s in sets]
    if len(set(ids)) != len(ids):
        raise ValueError(f"duplicate firmware ids: {ids}")
    cmp = compare(sets)
    parts = [f"<h1>{esc(title)}</h1>",
             "<p class='note'>Tables decoded from the firmware applications by mstarfw; every statement is measured from the stored bytes "
             "unless tagged [I] (inferred) or [U] (unknown). The line selector above hides firmwares in the charts; identical lines are drawn once in the "
             "text colour, differing ones in each firmware's colour with interleaved dashes.</p>",
             overview.firmware_table(sets, cmp), "<h2>What differs</h2>", overview.summary_list(cmp), overview.presence_matrix(cmp), HOW]
    for fam, name, note in SECTIONS:
        parts += [f"<h2 id='{fam}'>{name}</h2><p class='note'>{note}</p>", curves.curve_section(cmp, fam)]
    parts += ["<h2 id='gamut'>Primaries and gamut</h2>", "<p class='note'>Panel primaries and the source colour-space records, CIE 1931 xy.</p>",
              f"<div class='grid'><figure style='grid-column:1/-1'>{cie.cie_diagram(cmp)}<figcaption>Dashed triangles: BT.709, DCI-P3 (D65), BT.2020. Coloured: panel primaries.</figcaption></figure></div>",
              cie.primaries_table(cmp),
              "<h2 id='ycc'>YCC to RGB matrices</h2>", matrices.matrix_section(cmp, "matrices_ycc"),
              "<h2 id='preset'>Preset gain matrices</h2>", matrices.matrix_section(cmp, "matrices_preset"),
              "<h2 id='overdrive'>Overdrive</h2>"]
    od = cmp.family("overdrive")
    parts.append(overdrive.overdrive_section(cmp, od[0]) if od else "<p class='note'>No overdrive grid was found.</p>")
    parts += ["<h2 id='nf'>Coverage</h2>", overview.not_found_table(sets)]
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><style>{style.CSS}</style></head><body>{_bar(cmp)}<main>{''.join(parts)}</main>"
            f"<script>{style.JS}</script></body></html>")
