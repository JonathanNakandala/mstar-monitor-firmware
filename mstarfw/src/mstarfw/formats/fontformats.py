"""tNoF font conversion and editing (library side of the `font` commands).

Folder export/import (PNG per glyph + manifest.json), BDF and PSF2 in both directions, a TrueType rasteriser (Pillow,
optional), diff, add/remove of code points and script coverage. Everything returns new bytes or a new `Font`; nothing
here touches a file except the folder/format helpers that are handed explicit paths.

Code points: the font's block codes are taken to be Unicode code points [I]. This is certain for Latin (0x41 is `A`)
and is the working assumption for the CJK ranges of the Dough fonts [U]."""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

from mstarfw.codecs.resources import Font
from mstarfw.core.errors import FormatError, MstarfwError, UnsupportedError
from mstarfw.formats.fontboxes import Boxer, check_covers
from mstarfw.formats.fontimages import glyph_png, png_rows

# ---- code maps ---------------------------------------------------------------------------------------------


def code_map(f: Font) -> dict[int, int]:
    """code point -> glyph index for every code in the blocks (first block wins on overlap, as Font.index)."""
    m: dict[int, int] = {}
    for a, b, i in f.blocks:
        for c in range(a, b + 1):
            m.setdefault(c, i + c - a)
    return m


def parse_codes(spec: str) -> list[int]:
    """'0x41-0x5A,0x3042,abc' -> code points. Items: a number, a range lo-hi, or literal characters."""
    out: list[int] = []
    for item in re.split(r"[,\s]+", spec.strip()):
        if not item:
            continue
        m = re.fullmatch(r"(0[xX][0-9a-fA-F]+|U\+[0-9a-fA-F]+|\d+)(?:-(0[xX][0-9a-fA-F]+|U\+[0-9a-fA-F]+|\d+))?", item)
        if m:
            lo, hi = (int(x.replace("U+", "0x"), 0) if x else None for x in m.groups())
            out.extend(range(lo, (hi if hi is not None else lo) + 1))
        else:
            out.extend(ord(ch) for ch in item)
    return out


SCRIPTS: list[tuple[str, int, int]] = [
    ("Latin (basic)", 0x20, 0x7E), ("Latin (supplement and extended)", 0xA0, 0x24F), ("Greek", 0x370, 0x3FF),
    ("Cyrillic", 0x400, 0x52F), ("Hebrew and Arabic", 0x590, 0x6FF), ("Thai", 0xE00, 0xE7F),
    ("Hangul jamo", 0x1100, 0x11FF), ("Punctuation and symbols", 0x2000, 0x2BFF), ("CJK symbols", 0x3000, 0x303F),
    ("Hiragana", 0x3040, 0x309F), ("Katakana", 0x30A0, 0x30FF), ("CJK ideographs", 0x3400, 0x9FFF),
    ("Hangul syllables", 0xAC00, 0xD7AF), ("Fullwidth forms", 0xFF00, 0xFFEF),
]


def script_of(code: int) -> str:
    for name, a, b in SCRIPTS:
        if a <= code <= b:
            return name
    return "other"


def script_coverage(f: Font) -> list[dict]:
    """Per script: codes present, size of the script's range (None for 'other') and the first/last present code."""
    codes = sorted(code_map(f))
    res = []
    for name, a, b in SCRIPTS + [("other", 0, -1)]:
        have = [c for c in codes if script_of(c) == name]
        if have:
            res.append({"script": name, "present": len(have), "range_size": (b - a + 1) if b >= 0 else None,
                        "first": have[0], "last": have[-1]})
    return res


def text_coverage(f: Font, text: str) -> dict:
    cm = code_map(f)
    chars = sorted({ord(c) for c in text if c not in "\r\n"})
    missing = [c for c in chars if c not in cm]
    return {"checked": len(chars), "missing": missing, "by_script": {s: [c for c in missing if script_of(c) == s]
                                                                      for s in sorted({script_of(c) for c in missing})}}


# ---- building a font from code -> pixels -------------------------------------------------------------------

Rows = list[list[int]]


def _check_limits(f: Font) -> None:
    n = len(f.glyphs)
    if n > 0xFFFF:
        raise UnsupportedError(f"{n} glyphs: the code map holds 16-bit glyph indices")
    if len(f.bbox) != n:
        raise FormatError("bbox table and glyph list differ in length")
    for a, b, i in f.blocks:
        if not (0 <= a <= b <= 0xFFFF) or not (0 <= i and i + b - a < n):
            raise UnsupportedError(f"code block 0x{a:X}..0x{b:X} -> {i} cannot be represented (16-bit codes, glyph index < {n})")
    for bb in f.bbox:
        if len(bb) != 4 or not all(0 <= x <= 255 for x in bb):
            raise UnsupportedError(f"bbox {bb} does not fit 4 bytes")


def _same(f: Font, g: Font) -> bool:
    if (g.glyphs, g.blocks, g.bbox) != (f.glyphs, f.blocks, f.bbox):
        return False
    return g.boxed == f.boxed or all(g.glyph_pixels(i) == f.glyph_pixels(i) for i in range(len(f.glyphs)))


def finalise(f: Font) -> bytes:
    """Serialise and prove it: the bytes must parse back to the same glyphs, blocks and bboxes."""
    _check_limits(f)
    for attempt in (0, 1):
        data = f.serialise()
        try:
            g = Font.parse(data)
        except MstarfwError:
            g = None
        if g is not None and _same(f, g):
            return data
        if attempt == 0 and not f.boxed:  # a short last glyph can make the store ambiguous: pad every glyph to the stride
            st = f.stride or f.glyph_bytes
            f = dataclasses.replace(f, glyphs=[g.ljust(st, b"\0") for g in f.glyphs])
    raise UnsupportedError("the edited font does not re-parse to the same content; refusing to write it")


def apply_codes(template: Font, codes: dict[int, Rows]) -> Font:
    """A new font whose code set is exactly `codes` (code -> pixel rows).

    Same code set as the template: layout, glyph order and bytes are kept and only changed glyphs are repacked
    (aliased codes must agree). Different set: glyphs are laid out again in code order, blocks are the runs of
    consecutive codes, the glyph store is padded to the stride unless the font stores boxes only. An unchanged glyph
    keeps its box, any other gets one from its drawing (`fontboxes`). Orphan glyphs (not reachable by any code) are dropped in that case."""
    cm = code_map(template)
    tstride = template.stride or template.glyph_bytes

    boxer = Boxer(template)

    if set(codes) == set(cm):
        glyphs, bbox = list(template.glyphs), list(template.bbox)
        seen: dict[int, Rows] = {}
        for c, v in codes.items():
            i = cm[c]
            if seen.setdefault(i, v) != v:
                raise FormatError(f"codes sharing glyph {i} were given different pixels")
            glyphs[i], bbox[i] = boxer.place(v, i)
        return dataclasses.replace(template, glyphs=glyphs, bbox=bbox)
    order = sorted(codes)
    glyphs, bbox, blocks = [], [], []
    for k, c in enumerate(order):
        data, box = boxer.place(codes[c], cm.get(c))
        glyphs.append(data if template.boxed else data.ljust(tstride, b"\0"))
        bbox.append(box)
        if blocks and blocks[-1][1] == c - 1:
            blocks[-1] = (blocks[-1][0], c, blocks[-1][2])
        else:
            blocks.append((c, c, k))
    return dataclasses.replace(template, glyphs=glyphs, bbox=bbox, blocks=blocks)


def font_codes(f: Font) -> dict[int, Rows]:
    return {c: f.glyph_pixels(i) for c, i in sorted(code_map(f).items())}


def add_glyphs(f: Font, new: dict[int, Rows]) -> Font:
    codes = dict(font_codes(f))
    codes.update(new)
    return apply_codes(f, codes)


def remove_codes(f: Font, remove: list[int]) -> Font:
    cm = code_map(f)
    gone = [c for c in remove if c not in cm]
    if gone:
        raise FormatError("not in the font: " + ", ".join(f"0x{c:X}" for c in gone))
    return apply_codes(f, {c: f.glyph_pixels(i) for c, i in cm.items() if c not in set(remove)})


# ---- folder: PNG per glyph + manifest ------------------------------------------------------------------------


def export_dir(f: Font, out: Path) -> int:
    """New folder `out`: glyph_00000.png ..., manifest.json. Returns the glyph count."""
    out.mkdir(parents=True, exist_ok=False)
    cm = code_map(f)
    codes_of: dict[int, list[int]] = {}
    for c, i in sorted(cm.items()):
        codes_of.setdefault(i, []).append(c)
    glyphs = []
    for i in range(len(f.glyphs)):
        name = f"glyph_{i:05d}.png"
        (out / name).write_bytes(glyph_png(f, i, 1))
        glyphs.append({"index": i, "file": name, "codes": codes_of.get(i, []), "bbox": list(f.bbox[i])})
    man = {"format": "mstarfw-font-dir", "bpp": f.bpp, "width": f.width, "height": f.height, "stride": f.stride,
           "blocks": [{"first": a, "last": b, "index": i} for a, b, i in f.blocks], "glyphs": glyphs}
    (out / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return len(f.glyphs)


def import_dir(src: Path, template: Font) -> bytes:
    """Rebuild the container from a folder made by `export_dir` (PNGs may be edited, glyphs and blocks may be changed
    in the manifest). A changed drawing gets a new box unless the manifest's `bbox` was changed too. The template supplies header words, padding and trailer. Unchanged in, identical bytes out."""
    try:
        man = json.loads((src / "manifest.json").read_text())
        if man.get("format") != "mstarfw-font-dir":
            raise ValueError("format")
        w, h, bpp = man["width"], man["height"], man["bpp"]
    except (OSError, ValueError, KeyError) as e:
        raise FormatError(f"{src}: not a font folder (manifest.json: {e})")
    if (w, h, bpp) != (template.width, template.height, template.bpp):
        raise FormatError(f"folder is {w}x{h} at {bpp} bpp, template is {template.width}x{template.height} at {template.bpp} bpp")
    entries = sorted(man["glyphs"], key=lambda g: g["index"])
    if [g["index"] for g in entries] != list(range(len(entries))):
        raise FormatError("manifest glyph indices must be 0..n-1 without gaps")
    glyphs, bbox, boxer = [], [], Boxer(template)
    for g in entries:
        i, rows, box = g["index"], png_rows(template, (src / g["file"]).read_bytes()), tuple(g["bbox"])
        old = i if i < len(template.glyphs) else None  # unchanged pixels keep the stored bytes, padding bits included
        data, own = boxer.place(rows, old)
        if old is None or box != template.bbox[old]:  # a box written into the manifest by hand counts
            check_covers(template, rows, box, g["file"])
            if template.boxed and box != own:
                data = template.pack_glyph(rows, box)
            own = box
        glyphs.append(data)
        bbox.append(own)
    blocks = [(b["first"], b["last"], b["index"]) for b in man["blocks"]]
    return finalise(dataclasses.replace(template, glyphs=glyphs, bbox=bbox, blocks=blocks))


# ---- diff -----------------------------------------------------------------------------------------------------------


def diff_fonts(a: Font, b: Font) -> dict:
    ca, cb = code_map(a), code_map(b)
    both = sorted(set(ca) & set(cb))
    d = {"a": {"bpp": a.bpp, "size": [a.width, a.height], "codes": len(ca)}, "b": {"bpp": b.bpp, "size": [b.width, b.height], "codes": len(cb)},
         "only_a": sorted(set(ca) - set(cb)), "only_b": sorted(set(cb) - set(ca)), "shared": len(both)}
    d["comparable"] = (a.width, a.height) == (b.width, b.height)
    diffs = []
    if d["comparable"]:
        for c in both:
            pa, pb = a.glyph_pixels(ca[c]), b.glyph_pixels(cb[c])
            same = a.bpp == b.bpp  # mixed depths: compare ink / no ink only
            n = sum(1 for ra, rb_ in zip(pa, pb) for x, y in zip(ra, rb_) if (x != y if same else bool(x) != bool(y)))
            if n:
                diffs.append({"code": c, "pixels": n})
    d["differing"] = diffs
    d["identical_shared"] = d["comparable"] and not diffs
    return d
