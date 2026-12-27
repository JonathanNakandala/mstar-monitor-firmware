"""Glyph pictures for tNoF fonts: one glyph to and from a grey PNG (library side of the `font` commands)."""

from __future__ import annotations

from mstarfw.codecs.resources import Font
from mstarfw.core.errors import FormatError
from mstarfw.formats.images import png_decode, png_encode


def glyph_png(font: Font, idx: int, scale: int = 1) -> bytes:
    """One glyph as a grey PNG; grey level = value / (2**bpp - 1) * 255."""
    top = (1 << font.bpp) - 1
    px = font.glyph_pixels(idx)
    w, h = font.width * scale, font.height * scale
    buf = bytearray()
    for y in range(h):
        row = px[y // scale]
        for x in range(w):
            g = row[x // scale] * 255 // top
            buf += bytes((g, g, g, 255))
    return png_encode(w, h, bytes(buf))


def png_rows(font: Font, png: bytes) -> list[list[int]]:
    """Pixel rows from a PNG the size of one glyph cell (red channel, quantised to the font's depth)."""
    w, h, rgba = png_decode(png)
    if (w, h) != (font.width, font.height):
        raise FormatError(f"PNG is {w}x{h}, the font cell is {font.width}x{font.height}")
    top = (1 << font.bpp) - 1
    return [[(rgba[(y * w + x) * 4] * top + 127) // 255 for x in range(w)] for y in range(h)]
