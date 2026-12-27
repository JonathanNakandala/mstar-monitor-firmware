"""The monitor's 3D table over the live channel (firmware/livecal/cube.c): build one, send it, choose it or a built-in test,
read back what stock's download took.

On the UP2718Q the table is addressed by Y Cb Cr (BT.601) of the picture after stock's tone curve; `cube_axis.py` has the
measured place of each colour. The simple builder here takes the coding and the place as arguments, for tests and for
other monitors, and knows nothing about the tone curve."""

import importlib
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import calblock
import lut3d

from .link import CHUNK, GET, Link, Stop, ctl
from .model import pq_code, pq_nits

SELECT, BEGIN, DATA, COMMIT = 9, 10, 11, 12
KEEP = 13
PAGE, STORED_PAGE = 0xE3, 0xE4
FULL, PACKED = 0, 1
POINTS, BYTES, LIMIT = calblock.POINTS, calblock.CUBE_BYTES, calblock.LIMIT
STEP = 128  # of a packed offset
BRIGHT = 28032  # cube.h
FACTORS = ((1404, 1774, 715, 344), (1476, 1884, 572, 165))  # cube.c
CHOICES = {"off": 0, "t1": 1, "t2a": 2, "t2b": 3, "t4": 4, "sent": 5}
WITH_MODE = 1
POSITIONS = ("signal", "gamma22", "linear")
ENTRIES = ("reference", "zoned")
STORED_STATES = ("none named by the data", "loading from flash", "held", "refused: the data is in force without them")
# live.h LC_W_*
WHY = ("ok", "not read", "no good block", "damaged or half written", "too far from identity", "for another firmware",
       "for another monitor", "safe mode", "no memory")
# cal.h
REASONS = ("stock picture", "applied", "loading", "waits for HDR", "no calibration", "block damaged", "block version",
           "other firmware", "other monitor", "too far off", "contrast differs", "uniformity differs", "off in PIP/PBP",
           "needs Smart HDR Normal", "the HDR row is on", "suspended", "no memory")
HELD = {0: "stock's identity", 2: "test T1", 3: "test T2, second axis", 4: "test T2, third axis", 5: "test T4", 6: "the sent table", 7: "the data's table"}
CHOSEN = ("stock", "calibrated", "t1", "t2a", "t2b", "t4", "sent")

Words = list[tuple[int, int, int]]


def to_bytes(words: Words) -> bytes:
    if len(words) != POINTS:
        raise Stop(f"a table has {POINTS} entries")
    return b"".join(struct.pack("<3H", *point) for point in words)


def from_bytes(data: bytes) -> Words:
    if len(data) != BYTES:
        raise Stop(f"a table file is {BYTES} bytes, not {len(data)}")
    return [struct.unpack_from("<3H", data, 6 * i) for i in range(POINTS)]


def _bright(point, margin: int = 0) -> bool:
    """cube.c's `bright`; with a margin, so that rounding to the stored steps does not take a point below it."""
    y, cb, cr = point[0] - 0x1000, point[1] - 0x8000, point[2] - 0x8000
    need = (BRIGHT + margin - y) * 1024
    return all(max(r * cr, b * cb, -gr * cr - gb * cb) >= need for r, b, gr, gb in FACTORS)


def point_good(new, old) -> bool:
    """The monitor's rule for one point (cube_point_good): past LIMIT only darker or less saturated, and only if the
    strongest channel stays above PQ 0.5."""
    far = [c for c in range(3) if abs(new[c] - old[c]) > LIMIT]
    for c in far:
        low, high = (0, old[0]) if c == 0 else (0x8008, old[c]) if old[c] > 0x8000 else (old[c], 0x7FF8)
        if not low <= new[c] <= high:
            return False
    return not far or (_bright(old) and _bright(new, 64))


def check(words: Words, stock: Words) -> Words:
    """The monitor's own rule, so that a wrong file stops here."""
    try:
        calblock.deviation(words, stock)  # padding
    except calblock.CalError as e:
        raise Stop(str(e)) from e
    for i, (new, old) in enumerate(zip(words, stock, strict=True)):
        if not point_good(new, old):
            worst = max(abs(a - b) for a, b in zip(new, old, strict=True))
            raise Stop(f"entry {i} is {worst:#x} from identity; the monitor takes {LIMIT:#x}, and more only for a bright "
                       "colour that gets darker or less saturated and stays bright")
    return words


def build(function, stock: Words, coding: str, order: str = "012", position: str = "signal",
          full_nits: float | None = None) -> Words:
    """`function([r, g, b]) -> [r, g, b]` over PQ signal 0..1, as the table's 4,944 words.

    `coding`: what the stored columns are made of. `order`: column k holds component order[k] of (R, G, B) or (Y, Cb, Cr).
    `position`: what a component is at the table's place: "signal" the PQ signal, "linear" light as a share of
    `full_nits`, "gamma22" that light to the power 1/2.2. The change the function makes is added to stock's words, so
    that a function which changes nothing gives exactly stock's table, points outside RGB included."""
    if coding not in lut3d.ENCODINGS:
        raise Stop(f"coding: one of {', '.join(lut3d.ENCODINGS)}")
    if sorted(order) != ["0", "1", "2"]:
        raise Stop("order: a permutation of 012")
    if position not in POSITIONS:
        raise Stop(f"position: one of {', '.join(POSITIONS)}")
    if position != "signal" and not (full_nits and full_nits > 0):
        raise Stop(f"position {position} needs full_nits, the light a full value stands for")
    component_of = [int(c) for c in order]
    chroma = [coding != "rgb" and c > 0 for c in component_of]
    centre = [(0x8000 - lut3d.FLOOR) / span for span in lut3d.SPANS]

    def rgb_of(values: list[float]) -> list[float]:
        if coding == "rgb":
            return values
        kr, kb = lut3d.LUMA[coding]
        y, cb, cr = values
        r, b = y + (2 - 2 * kr) * cr, y + (2 - 2 * kb) * cb
        return [r, (y - kr * r - kb * b) / (1 - kr - kb), b]

    def values_of(rgb: list[float]) -> list[float]:
        if coding == "rgb":
            return rgb
        kr, kb = lut3d.LUMA[coding]
        y = kr * rgb[0] + (1 - kr - kb) * rgb[1] + kb * rgb[2]
        return [y, (rgb[2] - y) / (2 - 2 * kb), (rgb[0] - y) / (2 - 2 * kr)]

    def signal(v: float) -> float:
        if position == "signal":
            return v
        light = v if position == "linear" else v**2.2
        return float(pq_code(light * full_nits))

    def placed(s: float) -> float:
        if position == "signal":
            return s
        light = float(pq_nits(s)) / full_nits
        return light if position == "linear" else light ** (1 / 2.2)

    out = []
    for point in stock:
        if not point[0]:
            out.append((0, 0, 0))
            continue
        values = [0.0, 0.0, 0.0]
        for column, (word, component) in enumerate(zip(point, component_of, strict=True)):
            values[component] = (word - lut3d.FLOOR) / lut3d.SPANS[column] - (centre[column] if chroma[column] else 0)
        rgb = [min(max(v, 0.0), 1.0) for v in rgb_of(values)]
        new = [placed(min(max(s, 0.0), 1.0)) for s in function([signal(v) for v in rgb])]
        before, after = values_of(rgb), values_of(new)
        out.append(tuple(min(max(round(word + (after[c] - before[c]) * lut3d.SPANS[column]), 0), 0xFFFF)
                         for column, (word, c) in enumerate(zip(point, component_of, strict=True))))
    return check(out, stock)


def from_cube(path: Path):
    """A .cube file as a function (trilinear; domain 0..1)."""
    size, rows = calblock.read_cube(path)
    return lambda rgb: calblock.sample(size, rows, rgb)


def from_name(name: str):
    """`module:function`, imported."""
    module, _, function = name.partition(":")
    return getattr(importlib.import_module(module), function)


def packed(words: Words, stock: Words) -> bytes:
    """One signed offset a word, in steps of 128 (half an 8-bit step): off by 64 at the most."""
    offsets = []
    for new, old in zip(words, stock, strict=True):
        for a, b in zip(new, old, strict=True):
            offsets.append(round((a - b) / STEP))
    if min(offsets) < -128 or max(offsets) > 127:
        raise Stop("a word is too far from identity for the short coding; send it without --compact")
    return struct.pack(f"<{len(offsets)}b", *offsets)


def transfer(words: Words, stock: Words, compact: bool) -> tuple[int, bytes, list[tuple[int, bytes]]]:
    """(coding, the bytes the monitor will hold, the chunks that differ from what it starts with)."""
    check(words, stock)
    data = packed(words, stock) if compact else to_bytes(words)
    base = bytes(len(data)) if compact else to_bytes(stock)
    pieces = [(at, data[at : at + CHUNK]) for at in range(0, len(data), CHUNK)]
    return int(compact), data, [(at, piece) for at, piece in pieces if piece != base[at : at + len(piece)]]


@dataclass(frozen=True)
class Page:
    error: int
    chosen: str
    by_message: bool
    with_mode: bool
    reason: str
    taken: str  # by the last download of stock's HDR tables
    receiving: bool
    packed: bool
    sent: bool
    no_memory: bool
    received: int
    crc: int
    downloads: int
    registers: tuple[int, int] | None  # 7A:02, 7A:04; None: not in HDR

    @classmethod
    def parse(cls, data: bytes) -> "Page":
        if len(data) != 16 or data[0] != ctl.OPCODE or data[2] != PAGE:
            raise Stop(f"no answer about the 3D table (a build before C3 has none): {data.hex(' ')}")
        _, error, _, choice, reason, taken, flags, received, crc, downloads, r2, r4 = struct.unpack(">7BHIBBB", data)
        return cls(error, CHOSEN[(choice & 7) % len(CHOSEN)], bool(choice & 8), bool(choice & 16),
                   REASONS[reason % len(REASONS)], HELD.get(taken, f"? ({taken})"), bool(flags & 1), bool(flags & 2),
                   bool(flags & 4), bool(flags & 16), received, crc, downloads, (r2, r4) if flags & 8 else None)

    def text(self) -> str:
        if self.registers:
            r2, r4 = self.registers
            registers = (f"7A:02 = {r2:02x} (bit 0 gamma download {'off' if r2 & 1 else 'on'}), 7A:04 = {r4:02x} "
                         f"(bit 2 tone curve {'off' if r4 & 4 else 'on'}, bit 4 3D table {'off' if r4 & 16 else 'on'})")
        else:
            registers = "not read (no HDR picture)"
        how = f"{' by message' if self.by_message else ''}{', also under a Reference mode' if self.with_mode else ''}"
        sent = f"CRC {self.crc:08x}{' (packed)' if self.packed else ''}" if self.sent else "none"
        rows = {"chosen": self.chosen + how, "state": self.reason, "stock's last download took": self.taken,
                "sent table": sent, "transfer": f"receiving, {self.received} bytes" if self.receiving else "none",
                "downloads by this tool": self.downloads, "download bits": registers}
        return "\n".join(["3D table", *(f"  {k:26} {v}" for k, v in rows.items())]) + (
            "\n  the monitor had no memory for the transfer" if self.no_memory else "")


@dataclass(frozen=True)
class Stored:
    """Page 4: the 3D tables of the data in force."""

    state: str
    why: tuple[str, str]  # why copy A, copy B
    taken: str
    crc: int  # of the table of the mode on screen; 0: none
    held: tuple[str, ...]
    named: tuple[str, ...]

    @classmethod
    def parse(cls, data: bytes) -> "Stored":
        if len(data) != 16 or data[0] != ctl.OPCODE or data[2] != STORED_PAGE or data[1]:
            raise Stop(f"no answer about the stored tables (a build before C3 has none): {data.hex(' ')}")
        def why(code):
            table = f" ({ENTRIES[code >> 4]})" if code >> 4 else ""
            return WHY[(code & 15) % len(WHY)] + table
        names = lambda bits: tuple(n for i, n in enumerate(ENTRIES) if bits >> i & 1)  # noqa: E731
        return cls(STORED_STATES[data[3] % len(STORED_STATES)], (why(data[4]), why(data[5])),
                   HELD.get(data[6], f"? ({data[6]})"), int.from_bytes(data[9:13], "big"), names(data[14] & 15),
                   names(data[14] >> 4))

    def text(self) -> str:
        rows = {"the data's tables": f"{', '.join(self.named) or 'none'}: {self.state}", "copy A": self.why[0],
                "copy B": self.why[1], "of the mode on screen": f"CRC {self.crc:08x}" if self.crc else "none"}
        return "\n".join(["stored tables", *(f"  {k:26} {v}" for k, v in rows.items())])


class Cube:
    def __init__(self, link: Link):
        self.link = link

    def _ask(self, command: int, args: bytes) -> Page:
        self.link.messages += 1
        return Page.parse(ctl.ask(self.link.transport, ctl.payload(command, args)))

    def _order(self, command: int, args: bytes) -> Page:
        page = self._ask(command, args)
        if page.error:
            raise Stop(f"command {command} refused: {ctl.ERRORS[page.error % len(ctl.ERRORS)]}"
                       f"{' (no memory)' if page.no_memory else ''}")
        return page

    def status(self) -> Page:
        return self._order(GET, b"\3")

    def stored(self) -> Stored:
        self.link.messages += 1
        return Stored.parse(ctl.ask(self.link.transport, ctl.payload(GET, b"\4")))

    def keep(self, entry: str) -> None:
        """The sent table is set aside for `entry`, for a block that names it."""
        self._order(KEEP, bytes([ENTRIES.index(entry)]))

    def select(self, what: str, with_mode: bool = False) -> Page:
        return self._order(SELECT, bytes([CHOICES[what], WITH_MODE if with_mode and what != "off" else 0]))

    def confirm(self, what: str, tries: int = 20, pause: float = 0.5) -> Page:
        """Until stock's download has taken what was chosen; else the page that says why not."""
        wanted = {"off": 0, "t1": 2, "t2a": 3, "t2b": 4, "t4": 5, "sent": 6}[what]
        for _ in range(tries):
            page = self.status()
            if page.taken == HELD[wanted]:
                break
            self.link.sleep(pause)
        return page

    def send(self, words: Words, stock: Words, compact: bool = False) -> int:
        """Transfers and commits; the table in force changes only if all of it arrived. The number of messages."""
        coding, data, pieces = transfer(words, stock, compact)
        crc = struct.pack(">I", zlib.crc32(data))
        before = self.link.messages
        self._order(BEGIN, bytes([coding]) + crc)
        for at, piece in pieces:
            self._order(DATA, struct.pack(">H", at) + piece)
        page = self._order(COMMIT, crc)
        if not page.sent or page.crc != zlib.crc32(data):
            raise Stop(f"the monitor does not hold the table: {page.text()}")
        return self.link.messages - before
