"""Bitmaps and glyph sheets to and from PNG. Writing PNG needs nothing; reading PNG needs Pillow."""

from __future__ import annotations

import struct
import zlib

from mstarfw.codecs.resources import Bitmap, Font
from mstarfw.core.errors import FormatError, UnsupportedError


def png_encode(width: int, height: int, rgba: bytes) -> bytes:
    """A deterministic RGBA PNG."""
    if len(rgba) != width * height * 4:
        raise FormatError("RGBA buffer does not match width x height")
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw += rgba[y * width * 4 : (y + 1) * width * 4]

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def png_decode(data: bytes) -> tuple[int, int, bytes]:
    """(width, height, RGBA). Uses Pillow (group mstarfw)."""
    try:
        from PIL import Image
        import io
    except ImportError as e:  # pragma: no cover
        raise UnsupportedError("reading PNG needs Pillow: poetry add --group mstarfw pillow") from e
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGBA")
        return im.width, im.height, im.tobytes()


def bitmap_to_png(b: Bitmap) -> bytes:
    return png_encode(b.width, b.height, b.pixels_rgba())


def png_to_bitmap(png: bytes, fmt: int, expect: tuple[int, int] | None = None) -> Bitmap:
    w, h, rgba = png_decode(png)
    if expect and (w, h) != expect:
        raise FormatError(f"PNG is {w}x{h}, the bitmap slot is {expect[0]}x{expect[1]}")
    return Bitmap.from_rgba(w, h, fmt, rgba)


def font_sheet_png(font: Font, columns: int = 32, limit: int | None = None) -> bytes:
    """A grey sheet of the glyph cells, `columns` per row, in glyph index order."""
    n = len(font.glyphs) if limit is None else min(limit, len(font.glyphs))
    rows = (n + columns - 1) // columns
    w, h = columns * font.width, max(rows, 1) * font.height
    levels = [0, 85, 170, 255]
    buf = bytearray(b"\0\0\0\xff" * (w * h))
    for i in range(n):
        gx, gy = (i % columns) * font.width, (i // columns) * font.height
        px = font.glyph_pixels(i)
        for y, row in enumerate(px):
            for x, v in enumerate(row):
                g = levels[min(v, 3)] if font.bpp == 2 else (255 if v else 0)
                o = ((gy + y) * w + gx + x) * 4
                buf[o : o + 3] = bytes((g, g, g))
    return png_encode(w, h, bytes(buf))
