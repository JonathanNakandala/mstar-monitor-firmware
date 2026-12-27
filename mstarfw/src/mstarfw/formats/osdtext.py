"""The coded OSD text of the KTC / Cooler Master application, and its 12x18 run-length glyph table.

Facts, with tags (checked on the KTC M27P20 Pro and the Cooler Master GP27U application):

* [C] The factory (service) menu text is not ASCII and not UTF-16. It is one table of single-byte codes, NUL (0)
  between strings: 1..10 are the digits 0..9, 0x20..0x39 are A..Z, 0x3A..0x53 are a..z. "Auto Color" is
  `20 4E 4D 48 22 48 45 48 4B`. The same ids are used in both images (the table is 250 bytes in both builds).
* [I] 0x0E is ':' (read from "Sub:") and 0x0F is the word space (the Dell tables read "Niedrig kalibriert",
  "Reset All Settings", "Factory Reset" only with it as a space); 0x00 ends a string. 0x0B..0x0D and 0x10..0x1F are
  other symbols that are not mapped here (shown as `\\xNN`).
* [C] A table of 12x18 glyphs follows in the application, run-length coded: each 16-bit little-endian word is a
  4-bit repeat count (high nibble) and a 12-bit row bitmap (bit 11 is the leftmost pixel); a glyph is complete after
  18 rows. [C] The glyph order is ASCII order: the routine that loads them (KTC listing 0x268b21, GP27U 0x268b6f region)
  registers five runs with the OSD tile loader (0x290189: character, data pointer, 0): ' ' at glyph 0, '-' at glyph 1
  (glyphs 2 and 3 are '.' and '/'), '0' at glyph 4, 'A' at glyph 14, 'a' at glyph 40; so glyphs are
  ` -./0123456789A..Za..z` (66 in all) and `glyph_char` gives the character. The string codes are not glyph indices:
  digit code d (1..10) is glyph d + 3 and letter codes 0x20../0x3A.. are glyph code - 18; the codes 0x0B..0x0D and
  0x10..0x1F, and ':' (0x0E [I]), have no glyph in this table [U].
* [U] Where the user menu text (the Dell-style language tables) lives in these images: not as ASCII, UTF-16, the
  coded text above, the tNoF glyph indices, or an 0820-style container.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

ROWS = 18
WIDTH = 12
GLYPH_CHARS = " -./0123456789" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" + "abcdefghijklmnopqrstuvwxyz"  # 66 glyphs, ASCII order [C]


def glyph_char(index: int) -> str | None:
    """The character drawn by glyph `index` of the 12x18 factory glyph table, or None past its end."""
    return GLYPH_CHARS[index] if 0 <= index < len(GLYPH_CHARS) else None


def code_to_glyph(code: int) -> int | None:
    """Glyph index of a factory-menu string code (digits and letters only; other codes have no glyph here [U])."""
    if 1 <= code <= 10:
        return code + 3
    if 0x20 <= code <= 0x53:
        return code - 18
    return None
MAX_FILL = 90  # of 216 pixels; the densest text glyph seen is well under this
_PUNCT = {0x0E: ":", 0x0F: " "}


def code_to_char(b: int) -> str | None:
    if b == 0:
        return " "
    if 1 <= b <= 10:
        return str(b - 1)
    if b in _PUNCT:
        return _PUNCT[b]
    if 0x20 <= b <= 0x39:
        return chr(65 + b - 0x20)
    if 0x3A <= b <= 0x53:
        return chr(97 + b - 0x3A)
    return None


def char_to_code(c: str) -> int:
    for b in range(0x54):
        if code_to_char(b) == c:
            return b
    raise ValueError(f"no OSD code for {c!r}")


def encode(text: str) -> bytes:
    """Coded bytes for `text` (letters, digits, space, ':' and '/'), without a terminator."""
    return bytes(char_to_code(c) for c in text)


def decode(raw: bytes) -> str:
    return "".join(code_to_char(b) or f"\\x{b:02x}" for b in raw)


@dataclass(frozen=True)
class CodedText:
    offset: int
    text: str

    def as_dict(self) -> dict:
        return {"offset": self.offset, "text": self.text}


def find_coded_tables(app: bytes, min_bytes: int = 60, min_words: int = 8) -> list[dict]:
    """Runs of known OSD codes that read as words: [{offset, end, strings: [CodedText]}].

    A run is a maximal stretch of bytes that all map to a character; strings are its NUL-separated pieces. It is kept
    when it has at least `min_words` pieces with a capital followed by lower case letters (words), which rejects
    code and data that happen to fall in 0..0x53.
    """
    out = []
    n, i = len(app), 0
    ok = bytes(1 if code_to_char(b) is not None else 0 for b in range(256))
    while i < n:
        if not ok[app[i]] or app[i] == 0:
            i += 1
            continue
        j = i
        while j < n and ok[app[j]]:
            j += 1
        if j - i >= min_bytes:
            pieces, p = [], i
            for k in range(i, j + 1):
                if k == j or app[k] == 0:
                    if k > p:
                        pieces.append(CodedText(p, decode(app[p:k])))
                    p = k + 1
            words = [t for t in pieces if len(t.text) >= 3 and t.text[0].isupper() and t.text[1:3].islower()]
            if len(words) >= min_words:
                out.append({"offset": i, "end": j, "strings": pieces})
        i = j
    return out


# ---- glyphs --------------------------------------------------------------------------------------------------


def decode_glyph(data: bytes, offset: int) -> tuple[list[int], int] | None:
    """One 12x18 glyph from `offset`: (18 row bitmaps, offset after it), or None if it does not decode to 18 rows."""
    rows: list[int] = []
    p = offset
    pads = 0
    while len(rows) < ROWS:
        if p + 2 > len(data):
            return None
        (v,) = struct.unpack_from("<H", data, p)
        p += 2
        if v == 0:  # a zero pad word (seen at the start of some glyphs) carries no rows
            pads += 1
            if pads > 1:
                return None
            continue
        if v >> 12 == 0:
            return None
        rows += [v & 0xFFF] * (v >> 12)
    if len(rows) != ROWS or sum(r.bit_count() for r in rows) > MAX_FILL:
        return None  # a text glyph is a thin stroke drawing; solid blocks are tile graphics
    return rows, p


def find_glyph_table(app: bytes, min_glyphs: int = 40) -> tuple[int, list[list[int]]] | None:
    """The longest chain of consecutive decodable glyphs (at least `min_glyphs`): (offset, glyphs). A scan of every even
    offset; chains that start inside another chain are skipped."""
    best: tuple[int, list[list[int]]] | None = None
    covered = 0
    for start in range(0, len(app) - 2 * ROWS, 2):
        if start < covered:
            continue
        glyphs, p = [], start
        while (g := decode_glyph(app, p)) is not None:
            glyphs.append(g[0])
            p = g[1]
        if len(glyphs) >= min_glyphs:
            covered = p
            if best is None or len(glyphs) > len(best[1]):
                best = (start, glyphs)
    return best


def render(rows: list[int], on: str = "#", off: str = ".") -> list[str]:
    return ["".join(on if r >> (WIDTH - 1 - x) & 1 else off for x in range(WIDTH)) for r in rows]


def encode_glyph(rows: list[int]) -> bytes:
    """Run-length encode 18 rows (runs of at most 15); inverse of decode_glyph for the same runs."""
    out, i = bytearray(), 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j] == rows[i] and j - i < 15:
            j += 1
        out += struct.pack("<H", (j - i) << 12 | rows[i])
        i = j
    return bytes(out)
