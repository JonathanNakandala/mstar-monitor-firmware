"""Try a change of colours, positions or words on a copy, and save it as a patch file for the firmware tool.

A patch keeps every table at its size. A text can therefore only be replaced by one of the same length here; longer ones, icons and
fonts: `mstarfw strings`, `bitmaps` and `font`. Nothing here writes a firmware file.
"""

from __future__ import annotations

import struct

from mstarfw.image import patchfile

from . import bars
from .tables import APP_BASE

JOIN = 4  # changes this close together become one edit


def recolour(res, old: int, new: int) -> int:
    """Replace one colour (0xRRGGBB) wherever the menu uses it: fills, texts and level bars. Returns how often."""
    n = 0
    for record in (*res.tables.fills, *res.tables.texts):
        for name in ("colour", "colour_to"):
            value = getattr(record, name, None)
            if value is not None and value & 0xFFFFFF == old:
                setattr(record, name, value & 0xFF000000 | new)
                n += 1
    program = bytearray(res.tables.program)
    for address in bars.COLOURS.values():
        for at in (address - APP_BASE, address - APP_BASE + 4):
            value = struct.unpack_from("<I", program, at)[0]
            if value & 0xFFFFFF == old:
                struct.pack_into("<I", program, at, value & 0xFF000000 | new)
                n += 1
    res.tables.program = bytes(program)
    return n


def move(res, page: int, window: int, dx: int = 0, dy: int = 0, wider: int = 0, taller: int = 0) -> None:
    """Move or resize one window. Windows inside it do not follow: each has its own place."""
    p = res.tables.places[page - 1][window]
    p.x, p.y, p.w, p.h = p.x + dx, p.y + dy, p.w + wider, p.h + taller


def reword(res, language: int, number: int, text: str) -> None:
    new = (text + "\0").encode("utf-16le")
    old = res.strings.languages[language][number]
    if old[:2] == b"\b\0":
        raise ValueError(f"text {number} is taken from another language; change it there")
    if len(new) != len(old):
        raise ValueError(f"text {number} has {len(old) // 2 - 1} characters, the new one {len(text)}: use `mstarfw strings set`")
    res.strings.languages[language][number] = new


def _changes(old: bytes, new: bytes) -> list[tuple[int, int]]:
    """[(start, end)] of the bytes that differ."""
    out: list[tuple[int, int]] = []
    for i in (i for i, (a, b) in enumerate(zip(old, new, strict=True)) if a != b):
        if out and i - out[-1][1] < JOIN:
            out[-1] = (out[-1][0], i + 1)
        else:
            out.append((i, i + 1))
    return out


def patch(before, after, name: str, family: str) -> str:
    """The text of a patch file that turns the menu of `before` into that of `after`."""
    targets = (("app", before.tables.pack(), after.tables.pack()),
               ("0820", before.strings.serialise(), after.strings.serialise()))
    edits = tuple(patchfile.Edit(target, start, old[start:end], new[start:end], "[U]")
                  for target, old, new in targets for start, end in _changes(old, new))
    if not edits:
        raise ValueError("nothing was changed")
    return patchfile.to_toml(patchfile.PatchFile(
        name=name, reason="menu change made with the menu simulator", evidence="[U]", family=family, edits=edits,
        description="Not tried on a monitor", image_sha256=(before.source_sha256,)))
