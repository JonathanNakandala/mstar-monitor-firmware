"""The box of a tNoF glyph: left, width, top, height of the drawing in its cell. The width moves the next letter along.

Dell's fonts (whole cells stored) hold the exact box of the ink. Fonts that store only the rows of the box (`Font.boxed`)
leave white space in it: all of them above and below, those of LG and Samsung also at the sides [C, read from the files].
A new drawing therefore gets a box with the margins of the glyph it replaces, or else the margins most common in the font [I].
"""

from __future__ import annotations

from collections import Counter

from mstarfw.codecs.resources import Font
from mstarfw.core.errors import FormatError

Rows = list[list[int]]
Box = tuple[int, int, int, int]


def ink(rows: Rows) -> Box | None:
    """The smallest box around every dot that is not background, None for an empty drawing."""
    ys = [y for y, row in enumerate(rows) if any(row)]
    if not ys:
        return None
    xs = [x for x in range(len(rows[0])) if any(row[x] for row in rows)]
    return xs[0], xs[-1] - xs[0] + 1, ys[0], ys[-1] - ys[0] + 1


def _margins(font: Font, idx: int) -> tuple[int, int] | None:
    left, width, _, _ = font.bbox[idx]
    got = ink(font.glyph_pixels(idx))
    return (got[0] - left, left + width - got[0] - got[1]) if got else None


def _common(values, default):
    found = Counter(v for v in values if v is not None).most_common(1)
    return found[0][0] if found else default


class Boxer:
    """Chooses boxes in the manner of one font; the font's own habits are read once."""

    def __init__(self, font: Font) -> None:
        self.font = font
        self.whole_cells = font.header[6] == 0
        n = len(font.glyphs)
        self.margins = (0, 0) if self.whole_cells else _common((_margins(font, i) for i in range(n)), (0, 0))
        self.span = _common((b[2:] for b in font.bbox), (0, font.height))

    def _blank(self, idx: int | None) -> Box:
        """A drawing without ink (a space) has only a width: that of the glyph it replaces, else of the font's own space."""
        f = self.font
        if idx is None:
            idx = f.index(0x20)
        if idx is not None:
            return f.bbox[idx]
        return (0, max(f.width // 4, 1), *((0, 1) if self.whole_cells else self.span))

    def box(self, rows: Rows, idx: int | None = None) -> Box:
        """The box for `rows`; `idx` is the glyph it replaces."""
        got = ink(rows)
        if got is None:
            return self._blank(idx)
        if self.whole_cells:
            return got
        f = self.font
        before, after = (_margins(f, idx) if idx is not None else None) or self.margins
        left = max(min(got[0] - before, got[0]), 0)
        right = min(max(got[0] + got[1] + after, got[0] + got[1]), f.width)
        span = f.bbox[idx][2:] if idx is not None else self.span
        top = min(got[2], span[0])
        return left, right - left, top, max(got[2] + got[3], span[0] + span[1]) - top

    def place(self, rows: Rows, idx: int | None = None) -> tuple[bytes, Box]:
        """Stored bytes and box for `rows`. Unchanged pixels keep the stored bytes and the box of glyph `idx`."""
        f = self.font
        if idx is not None and rows == f.glyph_pixels(idx):
            return f.glyphs[idx], f.bbox[idx]
        box = self.box(rows, idx)
        return f.pack_glyph(rows, box), box


def check_covers(font: Font, rows: Rows, box: Box, what: str) -> None:
    """A box chosen by hand must be inside the cell and, where only its rows are stored, hold all the ink."""
    left, width, top, height = box
    if left + width > font.width or top + height > font.height:
        raise FormatError(f"{what}: the box {list(box)} (left, width, top, height) does not fit the {font.width}x{font.height} cell")
    got = ink(rows)
    if font.boxed and got and not (top <= got[2] and got[2] + got[3] <= top + height):
        raise FormatError(f"{what}: this font stores only the rows inside the box, and the box {list(box)} cuts off rows with ink")
