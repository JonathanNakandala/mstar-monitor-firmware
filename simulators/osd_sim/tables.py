"""The menu tables inside the Dell UP2718Q's program (firmware M2T102), read into objects and written back.

An address is a run-time address: place in the unpacked program + 0x203800. Every table is read into records and packed again
to the same bytes; `Tables` refuses a program where they do not fit together.

  pages      7 x 48 bytes   entry 0 is unused; pages 1 to 6: number of windows, where their tables are, size
  pictures   60 x 16        which picture of partition 0810, colour key, alpha
  fills      28 x 12        colour from, colour to, gradient (ARGB)
  texts      393 x 12       font, text number in partition 0820, colour, alignment, gap between letters
  windows    20 bytes each  kind of window, start state, its neighbours for the arrow keys, its key table
  places     12 bytes each  parent, last window below it, x, y, width, height
  styles     12 bytes each  what to draw when normal, focused, disabled: three pointers to lists of (part, number)
  keys       4 bytes each   button number, action number; ends with two zeros
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

APP_BASE = 0x203800
PAGES, PICTURES, FILLS, TEXTS = 0x3EFFBC, 0x3F010C, 0x3F04CC, 0x3F061C
PLACES, PLACE_POINTERS, STYLES = 0x3F18D8, 0x3F67A4, 0x3F67C0
N_PICTURES, N_FILLS, N_TEXTS = 60, 28, 393
MAX_WINDOWS = 4096
PART_FILL, PART_TEXT, PART_PICTURE = 2, 3, 4  # the parts a style list can hold and this model draws


class _Record:
    """A fixed-size record: `FORMAT` is its layout, the dataclass fields are its values in order."""

    FORMAT = ""

    @classmethod
    def size(cls) -> int:
        return struct.calcsize(cls.FORMAT)

    @classmethod
    def read(cls, data: bytes, at: int):
        return cls(*struct.unpack_from(cls.FORMAT, data, at))

    def pack(self) -> bytes:
        return struct.pack(self.FORMAT, *(getattr(self, name) for name in self.__dataclass_fields__))


@dataclass
class Page(_Record):
    FORMAT = "<9IBB10s"
    n_windows: int
    windows: int
    alphas: int
    keys: int
    plane: int
    x: int
    y: int
    w: int
    h: int
    alpha_on: int  # whether the page uses a constant alpha
    alpha: int
    tail: bytes


@dataclass
class Picture(_Record):
    FORMAT = "<HBBIIB3s"
    index: int
    colour_key: int
    pad: int
    key_from: int
    key_to: int
    alpha: int
    tail: bytes


@dataclass
class Fill(_Record):
    FORMAT = "<III"
    colour: int
    colour_to: int
    gradient: int


@dataclass
class Text(_Record):
    FORMAT = "<BBHIBBBB"
    font: int
    pad: int
    string: int
    colour: int
    align: int
    flags: int
    gap: int
    pad2: int

    @property
    def spacing(self) -> int:
        """Pixels between two letters."""
        return self.gap if self.flags & 0x40 else 0


@dataclass
class Window(_Record):
    FORMAT = "<B3sIB3sII"
    kind: int
    pad: bytes
    data: int
    state: int  # bit 0: shown at the start, bit 1: can have the focus
    pad2: bytes
    neighbours: int
    keys: int


@dataclass
class Place(_Record):
    FORMAT = "<HHhhhh"
    parent: int
    last: int  # the last window below this one: windows are numbered depth first
    x: int
    y: int
    w: int
    h: int


class Tables:
    def __init__(self, program: bytes) -> None:
        self.program = bytes(program)
        try:
            self._read()
        except (struct.error, IndexError):
            raise ValueError("this file does not hold the Dell UP2718Q's menu tables") from None

    def _many(self, kind, address: int, count: int) -> list:
        start = address - APP_BASE
        if start < 0 or start + count * kind.size() > len(self.program):
            raise IndexError(address)
        return [kind.read(self.program, start + i * kind.size()) for i in range(count)]

    def _read(self) -> None:
        self.pages = self._many(Page, PAGES, 7)
        counts = [p.n_windows for p in self.pages[1:]]
        pointers = [w[0] for w in self._raw(PLACE_POINTERS, 7, "<I")]
        starts = [PLACES + 12 * sum(counts[:i]) for i in range(6)]
        if not all(0 < n < MAX_WINDOWS for n in counts) or pointers[1:] != starts:
            raise IndexError("page table")
        self.pictures = self._many(Picture, PICTURES, N_PICTURES)
        self.fills = self._many(Fill, FILLS, N_FILLS)
        self.texts = self._many(Text, TEXTS, N_TEXTS)
        self.windows = [self._many(Window, p.windows, p.n_windows) for p in self.pages[1:]]
        self.places = [self._many(Place, at, n) for at, n in zip(starts, counts)]
        styles = self._raw(STYLES, sum(counts), "<3I")
        self.styles = [styles[sum(counts[:i]) : sum(counts[: i + 1])] for i in range(6)]
        self.key_tables = {p: self._pairs(p) for ws in self.windows for p in {w.keys for w in ws} if p}
        self.style_lists = {p: self._style_list(p) for p in {p for three in styles for p in three if p}}

    def _raw(self, address: int, count: int, layout: str) -> list[tuple]:
        size, start = struct.calcsize(layout), address - APP_BASE
        if start < 0:
            raise IndexError(address)
        return [struct.unpack_from(layout, self.program, start + i * size) for i in range(count)]

    def _pairs(self, address: int) -> list[tuple[int, int]]:
        out = []
        while (pair := self._raw(address + 4 * len(out), 1, "<HH")[0]) != (0, 0):
            out.append(pair)
        return out

    def _style_list(self, address: int) -> list[tuple[int, int]]:
        """[(part, number in that part's table)]; each entry is 16 bits in a 32-bit slot."""
        return [(v & 31, v >> 5) for v, _ in self._pairs_until_zero(address)]

    def _pairs_until_zero(self, address: int) -> list[tuple[int, int]]:
        out = []
        while (pair := self._raw(address + 4 * len(out), 1, "<HH")[0])[0]:
            out.append(pair)
        return out

    def neighbours(self, page: int, window: int) -> tuple[int, ...] | None:
        """The windows that up, down, left and right lead to."""
        at = self.windows[page - 1][window].neighbours
        return self._raw(at, 1, "<4H")[0] if at else None

    def actions(self, page: int, window: int) -> dict[int, int]:
        """Button number -> action number of one window."""
        return dict(self.key_tables.get(self.windows[page - 1][window].keys, ()))

    def window_alphas(self, page: int) -> dict[int, tuple[int, int, int]]:
        """Windows drawn half transparent: window -> alpha when normal, focused, disabled."""
        out, at = {}, self.pages[page].alphas
        while at:
            window, normal, focused, disabled = self._raw(at + 8 * len(out), 1, "<HBBB")[0]
            if window == 0xFFFF or len(out) >= MAX_WINDOWS:
                break
            out[window] = (normal, focused, disabled)
        return out

    def _regions(self):
        """(address, bytes) of the tables that can be edited."""
        yield FILLS, b"".join(f.pack() for f in self.fills)
        yield TEXTS, b"".join(t.pack() for t in self.texts)
        yield PLACES, b"".join(p.pack() for page in self.places for p in page)

    def pack(self) -> bytes:
        """The program with the edited tables in place. Its length never changes."""
        out = bytearray(self.program)
        for address, data in self._regions():
            out[address - APP_BASE : address - APP_BASE + len(data)] = data
        return bytes(out)
