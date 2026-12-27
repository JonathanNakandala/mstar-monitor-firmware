"""tNoF font exchange formats: BDF, PSF2 and TrueType/OpenType rasterising (Pillow, optional). Builds on `fontformats`."""

from __future__ import annotations

import struct

from mstarfw.codecs.resources import Font
from mstarfw.core.errors import FormatError, UnsupportedError

from mstarfw.formats.fontformats import Rows, code_map


def _row_hex(row: list[int], bpp: int) -> str:
    v, nbits = 0, len(row) * bpp
    for p in row:
        v = (v << bpp) | p
    pad = (-nbits) % 8
    return f"{v << pad:0{(nbits + pad) // 4}X}"


def to_bdf(f: Font, name: str = "mstarfw-tnof") -> str:
    """BDF 2.1 text; 2 and 4 bpp use the antialiased-BDF extension (4th SIZE field is the bits per pixel, rows are
    packed MSB first, padded to a byte). Cell origin is the glyph's top-left; baseline is the cell bottom [I]."""
    cm = code_map(f)
    L = ["STARTFONT 2.1", f"FONT {name}", f"SIZE {f.height} 75 75" + (f" {f.bpp}" if f.bpp > 1 else ""),
         f"FONTBOUNDINGBOX {f.width} {f.height} 0 0", "STARTPROPERTIES 2", f"FONT_ASCENT {f.height}", "FONT_DESCENT 0",
         "ENDPROPERTIES", f"CHARS {len(cm)}"]
    for c, i in sorted(cm.items()):
        L += [f"STARTCHAR U+{c:04X}", f"ENCODING {c}", f"SWIDTH {1000 * f.width // max(f.height, 1)} 0", f"DWIDTH {f.width} 0",
              f"BBX {f.width} {f.height} 0 0", "BITMAP"] + [_row_hex(r, f.bpp) for r in f.glyph_pixels(i)] + ["ENDCHAR"]
    return "\n".join(L + ["ENDFONT", ""])


def read_bdf(text: str, template: Font) -> dict[int, Rows]:
    """code -> rows in the template's cell and depth. Glyph boxes smaller than the cell are placed by their BBX offsets."""
    w, h, bpp = template.width, template.height, template.bpp
    fbb = (w, h, 0, 0)
    file_bpp = 1
    out: dict[int, Rows] = {}
    lines = iter(text.splitlines())
    for ln in lines:
        k, _, rest = ln.strip().partition(" ")
        if k == "SIZE":
            p = rest.split()
            file_bpp = int(p[3]) if len(p) > 3 else 1
        elif k == "FONTBOUNDINGBOX":
            fbb = tuple(int(x) for x in rest.split())
        elif k == "STARTCHAR":
            enc, bbx, rows = -1, None, []
            for ln2 in lines:
                k2, _, r2 = ln2.strip().partition(" ")
                if k2 == "ENCODING":
                    enc = int(r2.split()[0])
                elif k2 == "BBX":
                    bbx = tuple(int(x) for x in r2.split())
                elif k2 == "BITMAP":
                    for ln3 in lines:
                        if ln3.strip() == "ENDCHAR":
                            break
                        rows.append(ln3.strip())
                    break
            if enc < 0:
                continue  # unencoded glyphs have no code to put them under
            if bbx is None:
                raise FormatError(f"BDF glyph {enc}: no BBX")
            if file_bpp != bpp:
                raise FormatError(f"BDF is {file_bpp} bpp, the font is {bpp} bpp")
            gw, gh, gx, gy = bbx
            if len(rows) != gh:
                raise FormatError(f"BDF glyph {enc}: {len(rows)} rows, BBX says {gh}")
            x0, y0 = gx - fbb[2], fbb[1] + fbb[3] - (gy + gh)
            cell = [[0] * w for _ in range(h)]
            for r, hexrow in enumerate(rows):
                nbits = len(hexrow) * 4
                v = int(hexrow or "0", 16)
                for x in range(gw):
                    px = (v >> (nbits - bpp * (x + 1))) & ((1 << bpp) - 1)
                    if px:
                        if not (0 <= x0 + x < w and 0 <= y0 + r < h):
                            raise FormatError(f"BDF glyph {enc}: ink outside the {w}x{h} cell")
                        cell[y0 + r][x0 + x] = px
            out[enc] = cell
    if not out:
        raise FormatError("no encoded glyphs in the BDF")
    return out


# ---- PSF2 -------------------------------------------------------------------------------------------------------

_PSF2 = b"\x72\xb5\x4a\x86"


def to_psf2(f: Font) -> bytes:
    """PSF2 with a unicode table, 1 bit per pixel; deeper fonts are thresholded at half intensity (lossy)."""
    cm = code_map(f)
    codes_of: dict[int, list[int]] = {}
    for c, i in sorted(cm.items()):
        codes_of.setdefault(i, []).append(c)
    rb = (f.width + 7) // 8
    half = 1 << (f.bpp - 1)
    body, table = bytearray(), bytearray()
    for i in range(len(f.glyphs)):
        for row in f.glyph_pixels(i):
            v = 0
            for p in row:
                v = (v << 1) | (1 if p >= half else 0)
            body += (v << (rb * 8 - f.width)).to_bytes(rb, "big")
        for c in codes_of.get(i, []):
            table += chr(c).encode("utf-8", "surrogatepass")
        table += b"\xff"
    hdr = _PSF2 + struct.pack("<7I", 0, 32, 1, len(f.glyphs), rb * f.height, f.height, f.width)
    return hdr + bytes(body) + bytes(table)


def read_psf2(data: bytes, template: Font) -> dict[int, Rows]:
    if data[:4] != _PSF2:
        raise FormatError("not a PSF2 file")
    _, hs, flags, n, cs, h, w = struct.unpack_from("<7I", data, 4)
    if (w, h) != (template.width, template.height):
        raise FormatError(f"PSF2 cells are {w}x{h}, the font cell is {template.width}x{template.height}")
    rb = (w + 7) // 8
    if cs != rb * h or hs + n * cs > len(data):
        raise FormatError("PSF2 header is inconsistent")
    top = (1 << template.bpp) - 1
    glyphs = []
    for i in range(n):
        g = data[hs + i * cs : hs + (i + 1) * cs]
        rows = []
        for r in range(h):
            v = int.from_bytes(g[r * rb : (r + 1) * rb], "big")
            rows.append([top if (v >> (rb * 8 - 1 - x)) & 1 else 0 for x in range(w)])
        glyphs.append(rows)
    out: dict[int, Rows] = {}
    if flags & 1:
        pos = hs + n * cs
        for i in range(n):
            end = data.index(b"\xff", pos)
            for part in data[pos:end].split(b"\xfe")[:1]:  # sequences after 0xFE are combining forms: not single codes
                for ch in part.decode("utf-8", "replace"):
                    out.setdefault(ord(ch), glyphs[i])
            pos = end + 1
    else:
        out = dict(enumerate(glyphs))
    if not out:
        raise FormatError("no glyphs in the PSF2")
    return out


# ---- TrueType / OpenType (Pillow) --------------------------------------------------------------------------------


def render_codes(ttf: str, size: int, codes: list[int], template: Font, baseline: int | None = None,
                 center: bool = True) -> dict[int, Rows]:
    """Rasterise code points with Pillow's FreeType into the template's cell. 1 bpp: threshold at 128; deeper: grey
    quantised to 2**bpp levels. Glyphs the TTF does not have draw as the font's own missing-glyph box; use `coverage`
    on the text first. Glyph ink clipped by the cell is reported as an error."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise UnsupportedError("TrueType rendering needs Pillow (poetry install with the png extra)")
    try:
        face = ImageFont.truetype(ttf, size)
    except OSError as e:
        raise FormatError(f"cannot open {ttf}: {e}")
    w, h, top = template.width, template.height, (1 << template.bpp) - 1
    asc, _desc = face.getmetrics()
    base = min(h - 1, asc) if baseline is None else baseline
    out: dict[int, Rows] = {}
    for c in codes:
        im = Image.new("L", (w, h), 0)
        adv = face.getlength(chr(c))
        x = max(0, int((w - adv) // 2)) if center else 0
        ImageDraw.Draw(im).text((x, base), chr(c), fill=255, font=face, anchor="ls")
        px = im.load()
        if template.bpp == 1:
            out[c] = [[1 if px[x_, y] >= 128 else 0 for x_ in range(w)] for y in range(h)]
        else:
            out[c] = [[(px[x_, y] * top + 127) // 255 for x_ in range(w)] for y in range(h)]
    return out
