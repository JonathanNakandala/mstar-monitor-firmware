"""Resource containers found inside partitions: `MST\\0` bitmaps, `MST\\0` strings and `tNoF` fonts.

Each class has `parse(bytes)` and `serialise()`; `serialise(parse(x)) == x` is what the tests assert on real
data. Layouts were worked out from the images and re-checked against
the bytes; docs/architecture/file-format.md describes them.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from mstarfw.core import bulkcore
from mstarfw.core.errors import FormatError, UnsupportedError

MST = b"MST\0"
FMT_NAMES = {1: "ARGB1555", 2: "ARGB4444", 3: "I8", 4: "ARGB8888"}
BYTES_PER_PIXEL = {1: 2, 2: 2, 3: 1, 4: 4}


def _align8(n: int) -> int:
    return (n + 7) & ~7


# ---- bitmap container -----------------------------------------------------------------------------------


@dataclass
class Bitmap:
    width: int
    height: int
    fmt: int
    data: bytes  # w*h*bpp bytes, no padding

    def pixels_rgba(self) -> bytes:
        """RGBA bytes, 4 per pixel."""
        core = bulkcore.native()
        if core is not None and isinstance(self.data, (bytes, bytearray)) and (self.fmt == 3 or (self.fmt in (1, 2) and not len(self.data) % 2)):
            return core.bulk_pixels_rgba(self.fmt, bytes(self.data))
        out = bytearray()
        if self.fmt == 1:
            for (v,) in struct.iter_unpack("<H", self.data):
                out += bytes(((v >> s & 31) * 255 // 31) for s in (10, 5, 0))
                out.append(255 if v >> 15 else 0)
        elif self.fmt == 2:
            for (v,) in struct.iter_unpack("<H", self.data):
                out += bytes(((v >> s & 15) * 17) for s in (8, 4, 0))
                out.append((v >> 12 & 15) * 17)
        elif self.fmt == 3:
            for v in self.data:
                out += bytes((v, v, v, 255))
        elif self.fmt == 4:
            out = bytearray(len(self.data))
            out[0::4], out[1::4], out[2::4], out[3::4] = self.data[2::4], self.data[1::4], self.data[0::4], self.data[3::4]
        else:
            raise UnsupportedError(f"bitmap format {self.fmt}")
        return bytes(out)

    @classmethod
    def from_rgba(cls, width: int, height: int, fmt: int, rgba: bytes) -> "Bitmap":
        if len(rgba) != width * height * 4:
            raise FormatError("RGBA buffer does not match width x height")
        if fmt == 4:
            out = bytearray(len(rgba))
            out[0::4], out[1::4], out[2::4], out[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
            return cls(width, height, fmt, bytes(out))
        core = bulkcore.native()
        if core is not None and fmt in (1, 2, 3) and isinstance(rgba, (bytes, bytearray)):
            return cls(width, height, fmt, core.bulk_from_rgba(fmt, bytes(rgba)))
        out = bytearray()
        for i in range(0, len(rgba), 4):
            r, g, b, a = rgba[i : i + 4]
            if fmt == 1:
                out += struct.pack("<H", (a >= 128) << 15 | (r * 31 + 127) // 255 << 10 | (g * 31 + 127) // 255 << 5 | (b * 31 + 127) // 255)
            elif fmt == 2:
                out += struct.pack("<H", (a + 8) // 17 << 12 | (r + 8) // 17 << 8 | (g + 8) // 17 << 4 | (b + 8) // 17)
            elif fmt == 3:
                out.append((r * 299 + g * 587 + b * 114) // 1000)
            elif fmt == 4:
                out += bytes((b, g, r, a))
            else:
                raise UnsupportedError(f"bitmap format {fmt}")
        return cls(width, height, fmt, bytes(out))


@dataclass
class BitmapContainer:
    info: bytes  # the first 0x40 bytes; the size fields are rewritten by serialise
    bitmaps: list[Bitmap]
    align: int  # 1 (packed) or 8 (each bitmap zero padded to a multiple of 8)
    tail: bytes = b""

    @classmethod
    def parse(cls, data: bytes) -> "BitmapContainer":
        if len(data) < 0x42 or data[:4] != MST:
            raise FormatError("not an MST bitmap container")
        magic, hsize, bsize, typ = struct.unpack_from(">4sIII", data, 0)
        if typ != 1:
            raise FormatError(f"MST container type {typ} is not a bitmap container")
        n = struct.unpack_from(">H", data, 0x40)[0]
        if hsize != 0x42 + 5 * n or hsize > len(data):
            raise FormatError("bitmap container header size does not match its count")
        dims = [struct.unpack_from(">HH", data, 0x42 + 4 * i) for i in range(n)]
        fmts = list(data[0x42 + 4 * n : 0x42 + 5 * n])
        if any(f not in BYTES_PER_PIXEL for f in fmts):
            raise UnsupportedError("unknown bitmap format byte")
        last = None
        for align in (8, 1):
            try:
                c = cls._walk(data, hsize, dims, fmts, align)
            except FormatError as e:
                last = e
                continue
            if c.serialise() == data:
                return c
        raise last or FormatError("bitmap container does not re-serialise")

    @classmethod
    def _walk(cls, data, hsize, dims, fmts, align) -> "BitmapContainer":
        off, bms = hsize, []
        for (w, h), f in zip(dims, fmts):
            size = w * h * BYTES_PER_PIXEL[f]
            if off + size > len(data):
                raise FormatError("bitmap runs past the container")
            bms.append(Bitmap(w, h, f, bytes(data[off : off + size])))
            off += _align8(size) if align == 8 else size
        if off > len(data):
            off = len(data)
        return cls(bytes(data[:0x40]), bms, align, bytes(data[off:]))

    def serialise(self) -> bytes:
        n = len(self.bitmaps)
        parts = []
        for b in self.bitmaps:
            parts.append(b.data + (b"\0" * (_align8(len(b.data)) - len(b.data)) if self.align == 8 else b""))
        body = b"".join(parts) + self.tail
        info = bytearray(self.info)
        struct.pack_into(">4sIII", info, 0, MST, 0x42 + 5 * n, len(body), 1)
        return (
            bytes(info)
            + struct.pack(">H", n)
            + b"".join(struct.pack(">HH", b.width, b.height) for b in self.bitmaps)
            + bytes(b.fmt for b in self.bitmaps)
            + body
        )

    def replace(self, index: int, bitmap: Bitmap) -> None:
        old = self.bitmaps[index]
        if (bitmap.width, bitmap.height, bitmap.fmt) != (old.width, old.height, old.fmt):
            raise FormatError("a replacement bitmap must keep width, height and format")
        self.bitmaps[index] = bitmap


# ---- string container -----------------------------------------------------------------------------------


@dataclass
class StringContainer:
    info: bytes
    gap: bytes
    gap_hsize: int
    languages: list[list[bytes]]  # UTF-16LE strings per language

    @classmethod
    def parse(cls, data: bytes) -> "StringContainer":
        if len(data) < 0x48 or data[:4] != MST:
            raise FormatError("not an MST container")
        magic, hsize, bsize, typ, comp, dsize, enc = struct.unpack_from(">4sIIIHIH", data, 0)
        if typ != 2 or comp != 0 or enc != 3:
            raise FormatError("not a UTF-16LE string container")
        nl = struct.unpack_from(">I", data, 64)[0]
        if nl > 64 or 68 + 4 * nl > len(data):
            raise FormatError("implausible language count")
        toffs = struct.unpack_from(f">{nl}I", data, 68)
        langs = []
        for t in toffs:
            n = struct.unpack_from(">I", data, t)[0]
            offs = struct.unpack_from(f">{n + 1}I", data, t + 4)
            langs.append([bytes(data[hsize + offs[i] : hsize + offs[i + 1]]) for i in range(n)])
        c = cls(bytes(data[:64]), bytes(data[68 + 4 * nl : toffs[0]]), hsize, langs)
        if c.serialise() != data:
            raise FormatError("string container does not re-serialise")
        return c

    def serialise(self) -> bytes:
        nl = len(self.languages)
        pos = 68 + 4 * nl + len(self.gap)
        toffs = []
        for strs in self.languages:
            toffs.append(pos)
            pos += 4 + 4 * (len(strs) + 1)
        hsize = pos
        body, tables = bytearray(), []
        for strs in self.languages:
            offs = []
            for s in strs:
                offs.append(len(body))
                body += s
            offs.append(len(body))
            tables.append(struct.pack(f">I{len(offs)}I", len(strs), *offs))
        info = bytearray(self.info)
        struct.pack_into(">4sIIIHIH", info, 0, MST, hsize, len(body), 2, 0, len(body), 3)
        words = struct.unpack(f">{len(self.gap) // 4}I", self.gap)
        gap = struct.pack(f">{len(words)}I", *[hsize if w == self.gap_hsize else w for w in words])
        return bytes(info) + struct.pack(">I", nl) + struct.pack(f">{nl}I", *toffs) + gap + b"".join(tables) + bytes(body)

    def text(self, lang: int, sid: int) -> str:
        s = self.languages[lang][sid].decode("utf-16le")
        if s[:1] == "\b" and len(s) >= 2:
            return self.text(ord(s[1]), sid)
        return s.rstrip("\0")


# ---- tNoF font ------------------------------------------------------------------------------------------

FONT_TAG = 0x466F4E74
_FONT_HDR = "<13I"
_FONT_PAD_END = 0x80


@dataclass
class Font:
    header: tuple  # the 13 header words as read (offsets are recomputed on serialise)
    pad: bytes
    bbox: list[tuple[int, int, int, int]]
    blocks: list[tuple[int, int, int]]
    glyphs: list[bytes]
    trailer: bytes = b""
    stride: int = 0  # bytes per stored glyph (0: the header's glyph size); the most a glyph can take when `boxed`
    boxed: bool = False  # only the rows inside each glyph's box are stored, so glyphs differ in size

    @classmethod
    def parse(cls, data: bytes) -> "Font":
        if len(data) < _FONT_PAD_END or struct.unpack_from("<I", data, 0)[0] != FONT_TAG:
            raise FormatError("not a tNoF font")
        h = struct.unpack_from(_FONT_HDR, data, 0)
        _, bpp, n, w, ht, pitch, comp, bb_off, cm_off, nblk, gb, g_off, g_tot = h
        if bb_off + 4 * n > len(data) or cm_off + 6 * nblk > len(data) or g_off + g_tot > len(data):
            raise FormatError("font tables run past the data")
        bbox = [tuple(data[bb_off + 4 * i : bb_off + 4 * i + 4]) for i in range(n)]
        stride, boxed = gb, False
        if comp != 0 and n != 0:
            # comp != 0 is not compression: only the rows inside each glyph's box (left, width, top, height) are stored,
            # at full row width [C, all 166 fonts of this kind in the LG, KTC, Cooler Master, Dough and Samsung files].
            # A store that does not follow from the boxes falls back to one size for all; its last glyph may be short.
            if pitch == 0:
                raise UnsupportedError("tNoF row pitch is 0")
            rb = ((w + pitch * 8 - 1) // (pitch * 8)) * pitch * bpp
            if g_tot == rb * sum(b[3] for b in bbox) and all(b[2] + b[3] <= ht for b in bbox):
                stride, boxed = rb * ht, True
            elif g_tot % n == 0:
                stride = g_tot // n
            else:
                stride = rb * ht
                if not (n - 1) * stride < g_tot <= n * stride:
                    raise UnsupportedError("tNoF glyph store has an unknown layout")
        sizes = [rb * b[3] for b in bbox] if boxed else [stride] * n
        glyphs, at = [], g_off
        for size in sizes:
            glyphs.append(bytes(data[at : min(at + size, g_off + g_tot)]))
            at += size
        f = cls(
            h,
            bytes(data[0x34:_FONT_PAD_END]),
            bbox,
            [struct.unpack_from("<HHH", data, cm_off + 6 * i) for i in range(nblk)],
            glyphs,
            bytes(data[g_off + g_tot :]),
            stride,
            boxed,
        )
        if f.serialise() != data:
            raise FormatError("font does not re-serialise")
        return f

    @property
    def bpp(self) -> int:
        return self.header[1]

    @property
    def width(self) -> int:
        return self.header[3]

    @property
    def height(self) -> int:
        return self.header[4]

    @property
    def glyph_bytes(self) -> int:
        return self.header[10]

    @property
    def row_bytes(self) -> int:
        pitch = self.header[5]
        bits = pitch * 8
        return ((self.width + bits - 1) // bits) * pitch * self.bpp

    def serialise(self) -> bytes:
        n = len(self.glyphs)
        bb_off = _FONT_PAD_END
        cm_off = bb_off + 4 * n
        g_off = cm_off + 6 * len(self.blocks)
        h = list(self.header)
        h[2], h[7], h[8], h[9], h[11], h[12] = n, bb_off, cm_off, len(self.blocks), g_off, sum(len(g) for g in self.glyphs)
        out = bytearray(struct.pack(_FONT_HDR, *h)) + self.pad
        for b in self.bbox:
            out += bytes(b)
        for blk in self.blocks:
            out += struct.pack("<HHH", *blk)
        for g in self.glyphs:
            out += g
        return bytes(out) + self.trailer

    def index(self, code: int) -> int | None:
        for a, b, i in self.blocks:
            if a <= code <= b:
                return i + code - a
        return None

    def glyph_pixels(self, idx: int) -> list[list[int]]:
        g, rb, bpp = self.glyphs[idx], self.row_bytes, self.bpp
        if self.boxed:
            g = bytes(rb * self.bbox[idx][2]) + g
        g = g.ljust(rb * self.height, b"\0")
        rows = []
        for r in range(self.height):
            v = int.from_bytes(g[r * rb : (r + 1) * rb], "big")
            rows.append([(v >> (rb * 8 - bpp * (x + 1))) & ((1 << bpp) - 1) for x in range(self.width)])
        return rows

    def pack_glyph(self, rows: list[list[int]], box: tuple[int, int, int, int] | None = None) -> bytes:
        """Stored bytes of a cell of pixels. A `boxed` font stores only the rows of `box` (left, width, top, height)."""
        rb, bpp = self.row_bytes, self.bpp
        if self.boxed and box is None:
            raise FormatError("this font stores only the rows inside a glyph's box: the box is needed")
        out = bytearray()
        for r in range(self.height):
            v = 0
            for x in range(self.width):
                v = (v << bpp) | (rows[r][x] if r < len(rows) and x < len(rows[r]) else 0)
            out += (v << (rb * 8 - bpp * self.width)).to_bytes(rb, "big")
        if self.boxed:
            return bytes(out[rb * box[2] : rb * (box[2] + box[3])])
        return bytes(out).ljust(self.stride or self.glyph_bytes, b"\0")


def detect(data: bytes) -> str | None:
    """Name of the resource container, or None."""
    if data[:4] == MST and len(data) >= 0x10:
        typ = struct.unpack_from(">I", data, 12)[0]
        return {1: "mst-bitmaps", 2: "mst-strings"}.get(typ)
    if data[:4] == struct.pack("<I", FONT_TAG):
        return "tnof-font"
    return None
