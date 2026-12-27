"""A picture in memory with the few drawing operations a menu needs: fill, stretched picture, blended pixel.

The chip draws menus into a buffer with 5 bits per colour and one bit for "nothing here, show the video". `five_bits` copies
that. How the chip rounds when it stretches or blends is inferred.
"""

from __future__ import annotations

import struct
import zlib

VISIBLE_FROM = 85  # least coverage that makes an untouched pixel visible


def five_bits(v: int) -> int:
    """An 8-bit colour value as the menu buffer keeps it."""
    v >>= 3
    return (v << 3) | (v >> 2)


def rgb(argb: int) -> tuple[int, int, int]:
    return five_bits(argb >> 16 & 255), five_bits(argb >> 8 & 255), five_bits(argb & 255)


class Canvas:
    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.buf = bytearray(4 * w * h)  # RGBA; alpha 0: nothing drawn, the video shows

    def pixel(self, x: int, y: int) -> tuple[int, int, int, int]:
        return tuple(self.buf[4 * (y * self.w + x) :][:4])

    def _clip(self, x, y, w, h, clip):
        cx0, cy0, cx1, cy1 = clip or (0, 0, self.w, self.h)
        return max(x, cx0, 0), max(y, cy0, 0), min(x + w, cx1, self.w), min(y + h, cy1, self.h)

    def fill(self, x, y, w, h, colour, clip=None, alpha=255) -> None:
        x0, y0, x1, y1 = self._clip(x, y, w, h, clip)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes((*colour, 255)) * (x1 - x0)
        for yy in range(y0, y1):
            at = 4 * (yy * self.w + x0)
            if alpha == 255:
                self.buf[at : at + len(row)] = row
            else:
                for o in range(at, at + len(row), 4):
                    self._mix(o, colour, alpha)

    def _mix(self, o: int, colour, alpha: int) -> None:
        """Blend one pixel; one that was never drawn takes the colour."""
        b = self.buf
        if not b[o + 3]:
            b[o : o + 4] = bytes((*colour, 255))
            return
        for k in range(3):
            b[o + k] = (b[o + k] * (255 - alpha) + colour[k] * alpha) // 255

    def picture(self, rgba: bytes, sw: int, sh: int, x, y, w, h, clip=None, alpha=255) -> None:
        """Draw a picture stretched to w x h, taking the nearest pixel."""
        x0, y0, x1, y1 = self._clip(x, y, w, h, clip)
        if x1 <= x0 or y1 <= y0:
            return
        columns = [4 * ((xx - x) * sw // w) for xx in range(x0, x1)]
        for yy in range(y0, y1):
            line = 4 * ((yy - y) * sh // h) * sw
            at = 4 * (yy * self.w + x0)
            for i, c in enumerate(columns):
                p = rgba[line + c : line + c + 4]
                if not p[3]:
                    continue
                if alpha == 255:
                    self.buf[at + 4 * i : at + 4 * i + 4] = p
                else:
                    self._mix(at + 4 * i, p[:3], alpha)

    def blend(self, x, y, colour, coverage: int, alpha=255) -> None:
        """One pixel of a letter; `coverage` 0..255 says how much of it the letter fills."""
        o = 4 * (y * self.w + x)
        if self.buf[o + 3] and alpha == 255:
            self._mix(o, colour, coverage)
        elif coverage >= VISIBLE_FROM:  # one bit of transparency: all or nothing
            self._mix(o, colour, coverage * alpha // 255)

    def crop(self, x, y, w, h) -> Canvas:
        out = Canvas(w, h)
        out.paste(self, -x, -y)
        return out

    def paste(self, other: Canvas, x: int, y: int, alpha: int = 255) -> None:
        """Lay another canvas over this one; `alpha` 255 replaces, less blends."""
        x0, y0, x1, y1 = self._clip(x, y, other.w, other.h, None)
        if x1 <= x0:
            return
        for yy in range(y0, y1):
            src, at = 4 * ((yy - y) * other.w + x0 - x), 4 * (yy * self.w + x0)
            n = 4 * (x1 - x0)
            row = other.buf[src : src + n]
            if alpha == 255 and 0 not in row[3::4]:
                self.buf[at : at + n] = row
                continue
            for i in range(0, n, 4):
                if row[i + 3]:
                    if alpha == 255:
                        self.buf[at + i : at + i + 4] = row[i : i + 4]
                    else:
                        self._mix(at + i, row[i : i + 3], alpha)

    def smaller(self, n: int) -> Canvas:
        """Every n-th pixel."""
        out = Canvas(self.w // n, self.h // n)
        for y in range(out.h):
            for x in range(out.w):
                at = 4 * n * (y * self.w + x)
                out.buf[4 * (y * out.w + x) : 4 * (y * out.w + x) + 4] = self.buf[at : at + 4]
        return out

    def png(self, alpha: bool = False) -> bytes:
        lines = bytearray()
        for y in range(self.h):
            row = self.buf[4 * y * self.w : 4 * (y + 1) * self.w]
            if not alpha:
                del row[3::4]
            lines += b"\0" + row

        def chunk(name: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

        head = struct.pack(">IIBBBBB", self.w, self.h, 8, 6 if alpha else 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(bytes(lines), 6))
                + chunk(b"IEND", b""))


def solid(w: int, h: int, colour) -> Canvas:
    out = Canvas(w, h)
    out.fill(0, 0, w, h, colour)
    return out


def placeholder_video(w: int, h: int) -> Canvas:
    """Stands in for the video behind the menu: a grey gradient with a faint chequer."""
    out = Canvas(w, h)
    for y in range(h):
        base = 38 + 40 * y // max(1, h - 1)
        for x in range(0, w, 120):
            v = base + 6 * ((x // 120 + y // 120) % 2)
            out.fill(x, y, 120, 1, (v, v + 4, v + 12))
    return out


def difference(a: Canvas, b: Canvas) -> tuple[int, tuple[int, int, int, int] | None, Canvas]:
    """(pixels that differ, box around them, picture with them in red)."""
    if (a.w, a.h) != (b.w, b.h):
        raise ValueError(f"the pictures differ in size: {a.w} x {a.h} and {b.w} x {b.h}")
    out = solid(a.w, a.h, (40, 40, 40))
    at = [i for i in range(0, len(a.buf), 4) if a.buf[i : i + 4] != b.buf[i : i + 4]] if a.buf != b.buf else []
    for i in at:
        out.buf[i : i + 4] = bytes((255, 40, 40, 255))
    if not at:
        return 0, None, out
    xs, ys = [i // 4 % a.w for i in at], [i // 4 // a.w for i in at]
    return len(at), (min(xs), min(ys), max(xs), max(ys)), out
