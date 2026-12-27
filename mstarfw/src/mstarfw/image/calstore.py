"""The stored HDR calibration of the Dell custom menu, as far as a flash plan needs to know it: is a 64 KB block one of
those and nothing else? Written apart from fwtool's own check (fwtool/calstore.py, which also judges every value
and the 3D tables' distance from stock): a write has to pass both. Pure arithmetic on bytes; reports no per-unit number.

Layout: the block at 0, 3,696 bytes, CRC-32 at +12 over everything after it; a mask of
3D tables at +28 with their CRC-32s at +40; the application they belong to at +48; the tables, 22,248 bytes each.
"""

from __future__ import annotations

import struct
import zlib

COPY, SECTOR = 0x10000, 0x1000
LENGTH, HEADER = 3696, 64
TABLES, TABLE_BYTES = (0x4000, 0x9800), 22248
APP_ID = 0xC927621C  # the stock application's build id
_START_MODES = (0, 2, 3, 4)


def _blank(part: bytes) -> bool:
    return part in (bytes(len(part)), b"\xff" * len(part))


def problem(copy: bytes) -> str | None:
    """Why `copy` is not a whole calibration with nothing beside it, or None."""
    if len(copy) != COPY:
        return "not a 64 KB block"
    magic, version, header, length, crc, _sequence, start, looks, zero, sdr, mask = struct.unpack_from("<4sHHIIIBBHII", copy)
    if (magic, version, header, length) != (b"HDR2", 2, HEADER, LENGTH):
        return "no calibration block at its start"
    if crc != zlib.crc32(copy[16:LENGTH]):
        return "the block's checksum is wrong"
    if start not in _START_MODES or looks > 1 or zero or sdr or mask > 3 or any(copy[38:40]) or any(copy[56:64]):
        return "a header field of the block has a value nothing reads"
    crcs = struct.unpack_from("<II", copy, 40)
    app, unit = struct.unpack_from("<II", copy, 48)
    if app != (APP_ID if mask else 0) or (unit and not mask):
        return "the block's 3D tables are not for this application"
    spans = [(0, LENGTH)]
    for i, at in enumerate(TABLES):
        if mask >> i & 1:
            if zlib.crc32(copy[at : at + TABLE_BYTES]) != crcs[i]:
                return f"the 3D table at +{at:#x} is damaged"
            spans.append((at, at + TABLE_BYTES))
        elif crcs[i]:
            return "the block names a checksum for a 3D table it does not have"
    # Between the parts of a written sector: erased. A sector with no part of it: erased, or zeros as it always was.
    for sector in range(0, COPY, SECTOR):
        rest = bytearray(copy[sector : sector + SECTOR])
        used = False
        for lo, hi in spans:
            a, b = max(lo, sector) - sector, min(hi, sector + SECTOR) - sector
            if a < b:
                rest[a:b] = b"\xff" * (b - a)
                used = True
        if rest != b"\xff" * SECTOR and (used or any(rest)):
            return f"bytes at +{sector:#x} that belong to neither the block nor a 3D table"
    return None


def change_problem(copy: bytes, written: list[int]) -> str | None:
    """Why writing the sectors `written` (offsets into the copy) is neither a new calibration nor an erase."""
    if 0 not in written:
        return "the sector with the calibration's block does not change"
    if all(_blank(copy[s : s + SECTOR]) for s in range(0, COPY, SECTOR)):
        return None if all(copy[s] == 0xFF for s in written) else "a copy is taken away by erasing it"
    return problem(copy)
