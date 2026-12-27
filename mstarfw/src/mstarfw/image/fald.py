"""Find the local-dimming (LD / FALD) config struct in an MStar AEON application and decode it.

Library side of `mstarfw fald info`. Offline and read-only; only the inflated application is read (never the boot area,
Secure R2 or key partitions).

The struct is found by its data shape, with no dependency on any patch-anchoring module: 13 bytes
`00 00 08 00 00 00 08 00 .. (05|07) (05|07) ff` that sit at struct +0x20 (+0x24 / +0x28 for the newer layouts). The
struct itself starts with the u32 `03 00 00 00`. Three layout generations [C = read from bytes, I = inferred]:

    A  Dell build and LG 28MQ780 (same SDK build): struct as described below, spatial style blur (bit 6 set)
    B  HP U28, Samsung G5, Dough Spectrum One: same offsets as A, ring style, byte +0x0a = 1 [I: split from A is a heuristic]
    C4 KTC M27P20 Pro: +4 after offset 6, statistics grid as u16 at +8/+10
    C8 GP27U: +8 after offset 0, LED grid and statistics grid as u16 pairs (+8/+10, +12/+14)

Offsets below are for A/B; C adds the shift to every offset from 0x2c on (the rise/fall block moves with it).
    +0x2c global strength, +0x2d boot strength, +0x34 rise, +0x35 fall, +0x36/+0x37 thresholds lo/hi, +0x38 max speed,
    +0x3c style (bit 6: 5-tap blur, clear: ring), +0x40..+0x44 spatial weights, +0x47 min clamp.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from mstarfw.core.containers import DEFAULT_APP_BASE, app_base
from mstarfw.core.errors import FormatError, MstarfwError

if TYPE_CHECKING:
    from mstarfw.image.leftout import Area

ANCHOR = re.compile(rb"\x00\x00\x08\x00\x00\x00\x08\x00..[\x05\x07][\x05\x07]\xff", re.S)
ANCHOR_AT = 0x20  # offset of the anchor in an A/B struct
HEADER = b"\x03\x00\x00\x00"
SHIFTS = (0, 4, 8)  # A/B, C (KTC), C (GP27U)
RAM_DELTA = DEFAULT_APP_BASE  # RAM address = application offset + this, where the file states no other
STRUCT_SPAN = 0x50  # bytes that must exist from the struct start


def _u16(d: bytes, o: int) -> int:
    return d[o] | d[o + 1] << 8


@dataclass
class FaldConfig:
    start: int  # struct start, offset in the decompressed application
    shift: int
    layout: str  # "A", "B" or "C"
    led: tuple[int, int]
    stats: tuple[int, int]
    rise: int
    fall: int
    thr_lo: int
    thr_hi: int
    max_speed: int
    global_strength: int
    boot_strength: int
    style_byte: int
    weights: tuple[int, ...]
    min_clamp: int
    evidence: dict[str, str] = field(default_factory=dict)
    base: int = RAM_DELTA  # run-time address of the application's first byte

    @property
    def zones(self) -> int:
        return self.led[0] * self.led[1]

    @property
    def rise_offset(self) -> int:
        return self.start + 0x34 + self.shift

    @property
    def fall_offset(self) -> int:
        return self.rise_offset + 1

    @property
    def thr_offset(self) -> int:
        return self.rise_offset + 2

    @property
    def style(self) -> str:
        return "blur 5-tap (bit6 set)" if self.style_byte & 0x40 else "ring/style 2 (bit6 clear)"

    @property
    def ram(self) -> int:
        return self.start + self.base

    def as_dict(self) -> dict[str, Any]:
        h = lambda v: f"{v:#x}"  # noqa: E731
        return {
            "layout": self.layout, "shift": self.shift, "struct_offset": h(self.start), "struct_ram": h(self.ram),
            "led_grid": f"{self.led[0]}x{self.led[1]}", "zones": self.zones, "stats_grid": f"{self.stats[0]}x{self.stats[1]}",
            "rise": self.rise, "rise_offset": h(self.rise_offset), "fall": self.fall, "fall_offset": h(self.fall_offset),
            "threshold_lo": self.thr_lo, "threshold_hi": self.thr_hi, "threshold_offset": h(self.thr_offset),
            "max_speed": self.max_speed, "global_strength": self.global_strength, "boot_strength": self.boot_strength,
            "style": self.style, "style_byte": self.style_byte, "weights": list(self.weights), "min_clamp": self.min_clamp,
            "evidence": dict(self.evidence)}


def decode(d: bytes, start: int, shift: int, base: int = RAM_DELTA) -> FaldConfig | None:
    """Decode the struct at `start` for one candidate shift; None when the bytes do not fit that generation."""
    if start < 0 or start + STRUCT_SPAN + shift > len(d) or d[start:start + 4] != HEADER:
        return None
    if shift == 0:
        led, stats = (d[start + 6], d[start + 7]), (d[start + 4], d[start + 5])
    elif shift == 4:
        if d[start + 4:start + 6] != d[start + 6:start + 8]:
            return None
        led, stats = (d[start + 6], d[start + 7]), (_u16(d, start + 8), _u16(d, start + 10))
    else:
        if _u16(d, start + 4) != _u16(d, start + 8) or _u16(d, start + 6) != _u16(d, start + 10):
            return None
        led, stats = (_u16(d, start + 8), _u16(d, start + 10)), (_u16(d, start + 12), _u16(d, start + 14))
    if 0 in led or 0 in stats:
        return None
    ba = start + 0x34 + shift
    layout = "C" if shift else ("A" if (d[start + 0x0a] == 0 and d[start + 0x3c] & 0x40) else "B")
    ev = {"struct": "[C]", "grids": "[C]", "rise_fall": "[C]", "thresholds": "[C]", "boot_strength": "[C]", "style": "[C]",
          "layout": "[C]" if shift else "[I]", "meaning": "[I]"}
    return FaldConfig(start, shift, layout, led, stats, d[ba], d[ba + 1], d[ba + 2], d[ba + 3], d[ba + 4],
                      d[start + 0x2c + shift], d[start + 0x2d + shift], d[start + 0x3c + shift],
                      tuple(d[start + 0x40 + shift + i] for i in range(5)), d[start + 0x47 + shift], ev, base)


def find_configs(app: bytes, base: int = RAM_DELTA) -> list[FaldConfig]:
    """Every config struct in the application (the anchor is unique in all 20 library applications)."""
    out = []
    for m in ANCHOR.finditer(app):
        for shift in SHIFTS:
            cfg = decode(app, m.start() - ANCHOR_AT - shift, shift, base)
            if cfg:
                out.append(cfg)
                break
    return out


@dataclass
class Source:
    app: bytes
    kind: str  # "firmware image" or "raw application"
    app_stream_offset: int | None  # where the gzip stream of the application starts in the image
    left_out: tuple[Area, ...] | None = None  # closed areas, zeros in `app`; None for a raw application: not known
    base: int = RAM_DELTA  # run-time address of the application's first byte


def application_of(data: bytes, raw: bool = False) -> Source:
    """The inflated application of a firmware image; `raw` (or an unparseable image that contains the anchor) treats the
    bytes as an already decompressed application."""
    if not raw:
        from mstarfw.image import leftout
        from mstarfw.image.model import FirmwareImage

        try:
            img = FirmwareImage.parse(data)
            areas = leftout.of_image(img)
            return Source(leftout.blank(img.app.content, areas), "firmware image", img.app_start, tuple(areas), app_base(img.desc))
        except (MstarfwError, ValueError, IndexError, KeyError) as e:
            if not ANCHOR.search(data):
                raise FormatError(f"not a parseable firmware image and no FALD config shape in it ({e}); "
                                  "use --raw for a decompressed application") from e
    return Source(data, "raw application", None)
