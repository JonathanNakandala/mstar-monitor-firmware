"""A made-up monitor for the tests: tables, texts, pictures and fonts in the Dell's formats, none of them from a firmware.

Its menu has three categories. The window numbers are the real ones, because the model knows its rows by number.
"""

from __future__ import annotations

import struct
from types import SimpleNamespace

from mstarfw.codecs.resources import FONT_TAG, Bitmap, BitmapContainer, Font, StringContainer

from osd_sim import bars, tables
from osd_sim.tables import PART_FILL, PART_PICTURE, PART_TEXT

WINDOWS = 1100
FREE = 0x300000  # room for lists, keys and windows
BLACK, GREY, BLUE, WHITE = 0xFF000000, 0xFF333333, 0xFF5B9BD5, 0xFFD9D9D9
TRACK, IDLE, FOCUSED = 0xFFC0C0C0, 0xFF808080, 0xFF0000FF
WORDS = ["", "Dell X", "Picture", "Shape", "Others", "Aspect", "Sharp", "HDR", "Wide", "Auto", "4:3", "1:1", "Off", "Normal",
         "Vivid", "Reset", "Sure?", "No", "Yes", "In 1", "In 2", "--"]
SPANISH = {"Picture": "Imagen ", "Off": "No "}
ROW_KEYS = {14: 0x2A8, 18: 0x2A9, 36: 0x2AB, 17: 0x2AA, 67: 1}
BAR_KEYS = {14: 0x2AD, 18: 0x2AC, 36: 0x2B2, 17: 0x2AA}


class Program:
    """Builds the bytes that `Tables` reads."""

    def __init__(self) -> None:
        self.data = bytearray(0x3FF000 - tables.APP_BASE)
        self.free = FREE
        self.places = [tables.Place(0, i, 0, 0, 0, 0) for i in range(WINDOWS)]
        self.windows = [tables.Window(2, bytes(3), 0, 0, bytes(3), 0, 0) for _ in range(WINDOWS)]
        self.styles = [(0, 0, 0)] * WINDOWS
        self.texts = [tables.Text(5, 0, i % len(WORDS), WHITE, 1, 0x40, 1, 0) for i in range(tables.N_TEXTS)]
        self.texts[2].colour = BLUE

    def put(self, address: int, data: bytes) -> None:
        at = address - tables.APP_BASE
        self.data[at : at + len(data)] = data

    def add(self, data: bytes) -> int:
        address = self.free
        self.put(address, data)
        self.free += (len(data) + 7) & ~7
        return address

    def style(self, *parts) -> int:
        return self.add(b"".join(struct.pack("<HH", part | number << 5, 0) for part, number in parts) + bytes(4))

    def window(self, i, parent, last, rect=(0, 0, 0, 0), kind=2, normal=(), focused=None, keys=None, near=None) -> None:
        self.places[i] = tables.Place(parent, last, *rect)
        w = self.windows[i]
        w.kind, w.state = kind, 1 | (2 if keys else 0)
        if keys:
            w.keys = self.add(b"".join(struct.pack("<HH", *k) for k in keys.items()) + bytes(4))
        if near:
            w.neighbours = self.add(struct.pack("<4H", *near, i, i))
        self.styles[i] = (self.style(*normal), self.style(*(normal if focused is None else focused)), 0)

    def finish(self) -> bytes:
        counts = [WINDOWS, 1, 1, 3, 1, 1]
        extra = [tables.Place(0, 2, 0, 0, 100, 100), tables.Place(0, 2, 10, 10, 60, 40), tables.Place(1, 2, 10, 10, 30, 20)]
        one = tables.Window(2, bytes(3), 0, 1, bytes(3), 0, 0)
        fill = self.style((PART_FILL, 2))
        pages, places, styles = [tables.Page(*[0] * 11, bytes(10))], [], []
        alphas = self.add(struct.pack("<HBBB3xH6x", 1, 128, 128, 128, 0xFFFF))
        none = self.add(struct.pack("<H6x", 0xFFFF))
        for page, n in enumerate(counts, 1):
            windows = self.windows if page == 1 else [one] * n
            at = self.add(b"".join(w.pack() for w in windows))
            pages.append(tables.Page(n, at, alphas if page == 4 else none, 0, 0, 0, 0, 3840, 2160, 0, 0, bytes(10)))
            places.append(self.places if page == 1 else extra[:n] if n == 3 else [tables.Place(0, 0, 0, 0, 10, 10)])
            styles += self.styles if page == 1 else [(0, 0, 0), (fill, 0, 0), (fill, 0, 0)][:n]
        starts = [tables.PLACES + 12 * sum(counts[:i]) for i in range(6)]
        self.put(tables.PAGES, b"".join(p.pack() for p in pages))
        self.put(tables.PLACES, b"".join(p.pack() for page in places for p in page))
        self.put(tables.PLACE_POINTERS, struct.pack("<7I", 0, *starts))
        self.put(tables.STYLES, b"".join(struct.pack("<3I", *s) for s in styles))
        self.put(tables.TEXTS, b"".join(t.pack() for t in self.texts))
        colours = [BLACK, GREY, BLUE] + [0] * (tables.N_FILLS - 3)
        self.put(tables.FILLS, b"".join(tables.Fill(c, c, 0).pack() for c in colours))
        self.put(tables.PICTURES, b"".join(tables.Picture(i, 0, 0, 0, 0, 255, bytes(3)).pack() for i in range(tables.N_PICTURES)))
        for name, address in bars.COLOURS.items():
            colour = TRACK if "track" in name else FOCUSED if "focused" in name else IDLE
            self.put(address, struct.pack("<II", colour, colour))
        return bytes(self.data)


def _choices(p: Program, group: int, numbers, words, x: int) -> None:
    ring = [*numbers]
    for k, (i, word) in enumerate(zip(numbers, words)):
        y = 100 + 55 * k
        near = (ring[k - 1], ring[(k + 1) % len(ring)])
        p.window(i, group, i + 2, (x, y, 200, 55), 2, [(PART_FILL, 1)], [(PART_FILL, 2)], ROW_KEYS | {36: 0x2B2}, near)
        p.window(i + 1, i, i + 1, (x + 60, y, 100, 55), 7, [(PART_TEXT, WORDS.index(word))])
        p.window(i + 2, i, i + 2, (x + 20, y, 16, 55), 3, [(PART_PICTURE, 20)])


def program() -> bytes:
    p = Program()
    p.window(0, 0, WINDOWS - 1, (0, 0, 3840, 2160))
    p.window(2, 0, 2, (0, 632, 500, 67))
    p.window(28, 0, 600)
    p.window(29, 28, 346)
    p.window(30, 29, 37)
    p.window(31, 30, 31, (0, 0, 427, 632), 2, [(PART_FILL, 0)])
    p.window(32, 30, 32, (427, 0, 903, 632), 2, [(PART_FILL, 1)])
    p.window(38, 29, 43)
    p.window(39, 38, 39, (88, 26, 338, 58), 5, [(PART_TEXT, 1)])
    p.window(44, 29, 125)
    categories = {45: "Picture", 54: "Shape", 63: "Others"}
    ring = list(categories)
    for k, (i, word) in enumerate(categories.items()):
        y, text = 110 + 55 * k, WORDS.index(word)
        p.window(i, 44, i + 1, (1, y, 426, 55), 2, [(PART_FILL, 0)], [(PART_FILL, 1)], ROW_KEYS | {36: 0x2A7},
                 (ring[k - 1], ring[(k + 1) % 3]))
        p.window(i + 1, i, i + 1, (81, y, 346, 55), 7, [(PART_TEXT, text)])
    # Picture: brightness and contrast bars
    p.window(0x7E, 29, 0x86)
    for i, other, y in ((0x7F, 0x83, 200), (0x83, 0x7F, 300)):
        p.window(i, 0x7E, i + 3, (500, y, 700, 55), 2, [], [], BAR_KEYS | {36: 0x2C8}, (other, other))
        p.window(i + 2, i, i + 2, (600, y, 400, 11), 8)
        p.window(i + 3, i, i + 3, (1050, y, 100, 55), 5, [(PART_TEXT, WORDS.index("--"))])
    # Shape: three rows with their values beside them
    p.window(0xAF, 29, 0xC0)
    ring = [0xB0, 0xB2, 0xB8]
    for k, (i, word) in enumerate(zip(ring, ("Aspect", "Sharp", "HDR"))):
        y = 200 + 55 * k
        p.window(i, 0xAF, i + 1, (445, y, 433, 55), 2, [(PART_FILL, 1)], [(PART_FILL, 2)], ROW_KEYS, (ring[k - 1], ring[(k + 1) % 3]))
        p.window(i + 1, i, i + 1, (518, y, 300, 55), 7, [(PART_TEXT, WORDS.index(word))])
        p.window(0xBD + k, 0xBC, 0xBD + k, (954, y, 300, 55), 7, [(PART_TEXT, WORDS.index("--"))])
    p.window(0xBC, 0xAF, 0xBF, (1000, 300, 0, 0))
    # Others: factory reset
    p.window(0x125, 29, 0x127)
    p.window(0x126, 0x125, 0x127, (445, 200, 433, 55), 2, [(PART_FILL, 1)], [(PART_FILL, 2)], ROW_KEYS, (0x126, 0x126))
    p.window(0x127, 0x126, 0x127, (518, 200, 300, 55), 7, [(PART_TEXT, WORDS.index("Reset"))])
    # the lists
    p.window(347, 28, 600)
    p.window(0x188, 347, 0x1B0)
    p.window(0x189, 0x188, 0x195)
    _choices(p, 0x189, (0x18A, 0x18D, 0x190, 0x193), ("Wide", "Auto", "4:3", "1:1"), 900)
    p.window(0x196, 0x188, 0x198, (900, 100, 100, 420), 2, [], [], BAR_KEYS, (0x196, 0x196))
    p.window(0x197, 0x196, 0x197, (950, 100, 11, 300), 10)
    p.window(0x198, 0x196, 0x198, (900, 440, 100, 55), 5, [(PART_TEXT, WORDS.index("--"))])
    p.window(0x1A7, 0x188, 0x1B0)
    _choices(p, 0x1A7, (0x1A8, 0x1AB, 0x1AE), ("Off", "Normal", "Vivid"), 900)
    # the input box
    p.window(0x2F4, 0, 0x354)
    p.window(0x33C, 0x2F4, 0x354, (0, 0, 400, 300), 2, [(PART_FILL, 1)])
    _choices(p, 0x33C, (0x346, 0x349, 0x34C), ("Auto", "In 1", "In 2"), 0)
    # the question
    p.window(0x438, 0, 0x446, (0, 0, 300, 200), 2, [(PART_FILL, 1)])
    p.window(0x439, 0x438, 0x439, (10, 0, 280, 50), 5, [(PART_TEXT, 1)])
    for i, other, word, x in ((0x445, 0x446, "No", 160), (0x446, 0x445, "Yes", 20)):
        p.window(i, 0x438, i, (x, 100, 120, 55), 2, [(PART_FILL, 0), (PART_TEXT, WORDS.index(word))],
                 [(PART_FILL, 2), (PART_TEXT, WORDS.index(word))], ROW_KEYS | {36: 0x2A7}, (other, other))
    return p.finish()


def font() -> Font:
    """Letters 8 x 16 with 2 bits per pixel: a frame whose fill depends on the letter, 6 pixels wide."""
    first, last = 32, 255
    glyphs = []
    for code in range(first, last + 1):
        rows = [[3 if x in (0, 5) or y in (2, 13) else (code >> (x + y) % 8 & 1) * 2 for x in range(6)] + [0, 0] for y in range(16)]
        rows = [[0] * 8 if code == 32 or y < 2 or y > 13 else row for y, row in enumerate(rows)]
        glyphs.append(b"".join(sum(v << 14 - 2 * x for x, v in enumerate(row)).to_bytes(2, "big") for row in rows))
    n = len(glyphs)
    boxes, blocks, data = bytes((0, 6, 0, 16)) * n, struct.pack("<HHH", first, last, 0), b"".join(glyphs)
    head = struct.pack("<13I", FONT_TAG, 2, n, 8, 16, 1, 0, 0x80, 0x80 + 4 * n, 1, 32, 0x80 + 4 * n + 6, len(data))
    return Font.parse(head.ljust(0x80, b"\0") + boxes + blocks + data)


def strings() -> StringContainer:
    def pack(words):
        return [(w + "\0").encode("utf-16le") for w in words]

    spanish = [b"\b\0\0\0" if w not in SPANISH else s for w, s in zip(WORDS, pack([SPANISH.get(w, w) for w in WORDS]))]
    return StringContainer(bytes(64), b"", 0, [pack(WORDS), spanish])


def pictures() -> BitmapContainer:
    """96 pictures of 3 x 1 pixels: a colour of their own, the same again, and one that is transparent."""
    out = []
    for i in range(96):
        r, g, b = (i % 32) * 8, 255 - (i % 32) * 8, i * 2
        out.append(Bitmap.from_rgba(3, 1, 1, bytes((r, g, b, 255)) * 2 + bytes(4)))
    return BitmapContainer(bytes(64), out, 8)


class Image:
    """Stands in for mstarfw's FirmwareImage."""

    source_sha256 = "0" * 64

    def __init__(self, pictures_at: int = 0x810, strings_at: int = 0x820, content: bytes | None = None) -> None:
        self.app = SimpleNamespace(content=program() if content is None else content)
        self._parts = {pictures_at: pictures().serialise(), strings_at: strings().serialise()}
        self._parts |= dict.fromkeys((0x110, 0x111, 0x112, 0x120, 0x121, 0x122), font().serialise())

    def has_part(self, i: int) -> bool:
        return i in self._parts

    def part(self, i: int):
        return SimpleNamespace(content=self._parts[i])
