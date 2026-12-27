"""Render OSD menu text to pictures: a small indexed surface, glyph faces and a contact-sheet layout. Standard library only.

Two glyph sources are drawn [C for the glyph data, I for the layout]:

* `TnofFace`: a tNoF font (Dell 0110..0122, LG, the 18x18 KTC fonts); text is Unicode, the font's block codes are taken
  to be code points [I]. The stored cell is a fixed 32x32 (or 18x18); the cell has no known advance table (the 4-byte
  "bbox" entry is not understood [U]), so the layout is tight: the inked columns of each glyph plus a small gap, a blank glyph
  is a space of a third of the cell. This is a preview layout, not what the monitor draws.
* `PropFace`: the 12x18 run-length glyph store of the KTC / GP27U application (`menutext`): text is glyph indices, and the
  left/right padding of each glyph gives its advance exactly as `menutext.render_string` does.

Output is deterministic: a fixed palette, no metadata, no timestamps. `Surface.digest()` hashes the pixel indices (use
it for golden tests; PNG bytes depend on the zlib build).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Protocol

from mstarfw.codecs.resources import Font
from mstarfw.formats import menutext
from mstarfw.formats.images import png_encode

# Fixed palette: 0 background, 1..3 text (dark to light), 4 missing glyph, 5 rule, 6..8 row label (dark to light).
BG, MISSING, RULE = 0, 4, 5
PALETTE: tuple[tuple[int, int, int], ...] = (
    (0x1C, 0x1E, 0x24), (0x5A, 0x5E, 0x6A), (0xA8, 0xAD, 0xB8), (0xF2, 0xF4, 0xF8),
    (0xE5, 0x30, 0x30), (0x3A, 0x3D, 0x46), (0x2F, 0x5D, 0x8C), (0x4C, 0x8F, 0xD0), (0x7F, 0xBB, 0xFF),
)
TEXT_RAMP = (BG, 1, 2, 3)
LABEL_RAMP = (BG, 6, 7, 8)


@dataclass
class Surface:
    """An indexed picture (palette index per pixel), clipped on every draw."""

    width: int
    height: int
    data: bytearray = field(default_factory=bytearray)

    def __post_init__(self) -> None:
        if not self.data:
            self.data = bytearray(self.width * self.height)  # all BG (0)

    def put(self, x: int, y: int, v: int) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.data[y * self.width + x] = v

    def blit(self, x: int, y: int, rows: list[list[int]], ramp: tuple[int, ...] = TEXT_RAMP) -> None:
        for dy, row in enumerate(rows):
            for dx, v in enumerate(row):
                if v:
                    self.put(x + dx, y + dy, ramp[v])

    def hline(self, y: int, v: int = RULE) -> None:
        for x in range(self.width):
            self.put(x, y, v)

    def box(self, x: int, y: int, w: int, h: int, v: int = MISSING) -> None:
        """An outline with both diagonals: the mark of a glyph the face does not have."""
        for i in range(w):
            self.put(x + i, y, v)
            self.put(x + i, y + h - 1, v)
        for j in range(h):
            self.put(x, y + j, v)
            self.put(x + w - 1, y + j, v)
        for j in range(h):
            self.put(x + j * (w - 1) // max(h - 1, 1), y + j, v)
            self.put(x + (h - 1 - j) * (w - 1) // max(h - 1, 1), y + j, v)

    def digest(self) -> str:
        """SHA-256 of the dimensions and the palette indices (the stable identity of a picture)."""
        return hashlib.sha256(f"{self.width}x{self.height}:".encode() + bytes(self.data)).hexdigest()

    def png(self, scale: int = 1) -> bytes:
        s = max(1, scale)
        rgba = bytearray()
        for y in range(self.height):
            line = b"".join((bytes(PALETTE[v]) + b"\xff") * s for v in self.data[y * self.width : (y + 1) * self.width])
            rgba += line * s
        return png_encode(self.width * s, self.height * s, bytes(rgba))


# ---- faces --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Glyph:
    rows: tuple[tuple[int, ...], ...]  # levels 0..3, `height` rows
    advance: int


class Face(Protocol):
    height: int
    cell: int  # width of the "missing" box

    def glyph(self, code: int) -> Glyph | None: ...
    def encode(self, text: str) -> list[int]: ...
    def describe(self, code: int) -> str: ...


class TnofFace:
    """Unicode text over a tNoF font (tight layout, see the module note)."""

    def __init__(self, font: Font, name: str = "") -> None:
        self.font, self.name = font, name
        self.height, self.cell = font.height, max(font.width // 2, 6)
        self._cache: dict[int, Glyph | None] = {}
        self.gap = max(1, font.width // 12)

    def glyph(self, code: int) -> Glyph | None:
        if code in self._cache:
            return self._cache[code]
        idx = self.font.index(code) if code >= 0 else None
        g = None
        if idx is not None:
            top = (1 << self.font.bpp) - 1
            px = [[(v * 3 + top // 2) // top for v in row] for row in self.font.glyph_pixels(idx)]
            cols = [x for x in range(self.font.width) if any(r[x] for r in px)]
            if not cols:
                g = Glyph(tuple(() for _ in px), max(self.font.width // 3, 2))
            else:
                lo, hi = cols[0], cols[-1]
                g = Glyph(tuple(tuple(r[lo : hi + 1]) for r in px), hi - lo + 1 + self.gap)
        self._cache[code] = g
        return g

    def encode(self, text: str) -> list[int]:
        return [ord(c) for c in text]

    def describe(self, code: int) -> str:
        return f"U+{code:04X}"


_INVERSE: dict[str, int] = {}
for _i, _c in sorted(menutext.PAGE0.items(), reverse=True):  # the lowest glyph index wins for a repeated character
    _INVERSE[_c] = _i


class PropFace:
    """Glyph indices (or text that maps back to them) over the 12x18 proportional store of the KTC / GP27U application."""

    def __init__(self, font: menutext.PropFont, cmap=None) -> None:
        self.font = font
        self.reverse: dict[int, int] = cmap.reverse() if cmap is not None else {}  # discovered code point -> glyph index
        self.height, self.cell = menutext.ROWS, 8
        self._cache: dict[int, Glyph | None] = {}

    def glyph(self, code: int) -> Glyph | None:
        if code in self._cache:
            return self._cache[code]
        g = None
        if 0 <= code < self.font.count:
            hdr, rows = self.font.glyph(code)
            lo, hi = hdr >> 4, menutext.WIDTH - (hdr & 0xF)
            g = Glyph(tuple(tuple(3 if r >> (menutext.WIDTH - 1 - x) & 1 else 0 for x in range(lo, hi)) for r in rows), hi - lo + 1)
        self._cache[code] = g
        return g

    def encode(self, text: str) -> list[int]:
        """Characters of `PAGE0` and `{glyph:0xNNN}` tokens back to glyph indices; other characters get -ord (no glyph)."""
        out, i = [], 0
        while i < len(text):
            if text.startswith("{glyph:", i) and (j := text.find("}", i)) > 0:
                try:
                    out.append(int(text[i + 7 : j], 0))
                    i = j + 1
                    continue
                except ValueError:
                    pass
            c = text[i]
            out.append(_INVERSE.get(c, self.reverse.get(ord(c), -ord(c))))
            i += 1
        return out

    def describe(self, code: int) -> str:
        return f"glyph {code:#x}" if code >= 0 else f"U+{-code:04X}"


@dataclass
class Chain:
    """Faces tried in order for each code (same height); the first that has the glyph draws it."""

    faces: list[Face]

    @property
    def height(self) -> int:
        return self.faces[0].height

    def glyph(self, code: int) -> tuple[Glyph | None, Face]:
        for f in self.faces:
            g = f.glyph(code)
            if g is not None:
                return g, f
        return None, self.faces[0]

    def encode(self, text: str) -> list[int]:
        return self.faces[0].encode(text)


# ---- layout -------------------------------------------------------------------------------------------------


@dataclass
class Row:
    label: str
    text: str
    codes: list[int] | None = None  # explicit codes (stock KTC rows) instead of encoding `text`


@dataclass
class Line:
    codes: list[int]
    width: int
    missing: list[str]


def split_lines(chain: Chain, row: Row) -> list[list[int]]:
    """The codes of a row, one list per text line (a newline code starts a line; other control codes are dropped)."""
    codes = row.codes if row.codes is not None else chain.encode(row.text)
    lines: list[list[int]] = [[]]
    for c in codes:
        if c == 10:
            lines.append([])
        elif c >= 32 or c < 0 or row.codes is not None:
            lines[-1].append(c)
    return lines


def measure(chain: Chain, codes: list[int]) -> Line:
    w, miss = 0, []
    for c in codes:
        g, face = chain.glyph(c)
        if g is None:
            w += face.cell + 1
            miss.append(face.describe(c))
        else:
            w += g.advance
    return Line(codes, w, miss)


def draw_line(surf: Surface, x: int, y: int, chain: Chain, codes: list[int], ramp: tuple[int, ...] = TEXT_RAMP) -> None:
    for c in codes:
        g, face = chain.glyph(c)
        if g is None:
            surf.box(x, y, face.cell, chain.height)
            x += face.cell + 1
        else:
            surf.blit(x, y, [list(r) for r in g.rows], ramp)
            x += g.advance


PAD = 3


def render_row(chain: Chain, row: Row, label_width: int = 0, min_width: int = 0) -> tuple[Surface, list[str]]:
    """One menu row as its own picture: the label (blue), then the text; also the descriptions of missing glyphs."""
    lines = [measure(chain, ln) for ln in split_lines(chain, row)]
    lab = measure(chain, chain.encode(row.label))
    lw = max(label_width, lab.width + 2 * PAD) if row.label else 0
    width = max(min_width, lw + PAD + max(ln.width for ln in lines) + PAD)
    lh = chain.height + PAD
    surf = Surface(width, PAD + lh * len(lines))
    if row.label:
        draw_line(surf, PAD, PAD, chain, lab.codes, LABEL_RAMP)
    for i, ln in enumerate(lines):
        draw_line(surf, lw + PAD, PAD + i * lh, chain, ln.codes)
    return surf, [m for ln in lines for m in ln.missing]


def contact_sheet(chain: Chain, rows: list[Row], max_width: int = 1400) -> tuple[Surface, list[list[str]]]:
    """All `rows` stacked, one rule between rows; the label column is as wide as the widest label; text wider than
    `max_width` is clipped. Returns the picture and, per row, the missing-glyph descriptions."""
    label_w = max((measure(chain, chain.encode(r.label)).width for r in rows), default=0) + 2 * PAD
    parts = [render_row(chain, r, label_w) for r in rows]
    width = min(max_width, max((p[0].width for p in parts), default=label_w))
    height = sum(p[0].height + 1 for p in parts) or 1
    sheet = Surface(max(width, 1), height)
    y = 0
    for p, _ in parts:
        for dy in range(p.height):
            n = min(p.width, sheet.width)
            sheet.data[(y + dy) * sheet.width : (y + dy) * sheet.width + n] = p.data[dy * p.width : dy * p.width + n]
        y += p.height
        sheet.hline(y)
        y += 1
    return sheet, [m for _, m in parts]
