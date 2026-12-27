#!/usr/bin/env python3
"""Calibration data of the three HDR modes, as the custom menu's live build takes it (format 2).

    poetry run python firmware/livecal/format2.py SPEC.json --out sector.bin

SPEC.json has any of "reference", "zoned" and "pleasing", each with the keys of `format1.py` (no "blend"). "pleasing" takes no contrast, tone_peak or
clip_nits: those stay stock Vivid's. Any entry may have "switches" (a list of "six", "curve", "matched") and
"strength" (35..50): the test switches that belong to it. "reference" and "zoned" may have "table": a file of 29,664
bytes (`python -m liveloop cube build`), that mode's 3D table; then also the top level "unit" (the fingerprint of this
monitor, hex) is needed, and the output is a 64 KB copy (block, and each table at its place) instead of one sector. Top level: "sequence" (the flash copy with the higher one is used), "start" (the mode
after power-on: "stock", "reference", "zoned" or "pleasing") and "looks": {"natural": [65 values], "lively": [65 values]}, two curves for Pleasing.

It only reads and writes files. Writing a flash sector is another step, with the flash tool."""

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

import calblock
import format1

MAGIC, VERSION, HEADER, CRC_FROM = b"HDR2", 2, 64, 16
COPIES, SECTOR = (0xA30000, 0xA40000), 0x1000
ENTRIES = ("reference", "zoned", "pleasing")
PROFILE_BYTES, CURVE_BYTES = 988, 136
ENTRY_BYTES = PROFILE_BYTES + CURVE_BYTES
LOOKS = ("natural", "lively")
LOOKS_AT = HEADER + 3 * ENTRY_BYTES
LENGTH = LOOKS_AT + 2 * 2 * format1.CURVE_POINTS
START = {"stock": 0, "reference": 2, "zoned": 3, "pleasing": 4}
PLEASING_STOCK = {"contrast", "tone_peak", "clip_nits"}  # stock Vivid's own
# The test switches of the monitor's side. Each entry has two header bytes: these bits and the
# strength of "strength" (else 0). Blocks without them have 0 there.
SWITCHES = {"six": 1, "curve": 2, "matched": 4, "strength": 8}
STRENGTHS = range(35, 51)
SWITCHES_AT = 32
SWITCH_KEYS = {"switches", "strength"}
# The 3D tables: each word as a 12-bit offset from stock's identity in steps of 16, two in
# three bytes. Identity is exact, any word at most 8 of 65,536 off.
TABLE_AT = {"reference": 0x4000, "zoned": 0x9800}  # in the 64 KB copy
TABLE_WORDS, TABLE_BYTES, COPY = 4944 * 3, 22248, 0x10000
POINT_LIMIT, POINT_BRIGHT = 0x3200, 28032
POINT_FACTORS = ((1404, 1774, 715, 344), (1476, 1884, 572, 165))
APP_ID = calblock.APP_ID


def pack_table(words: bytes, identity) -> bytes:
    """A table file (three little-endian 16-bit words a point) as the monitor keeps it. `identity`: stock's table, 4,944
    points of three words."""
    if len(words) != 2 * TABLE_WORDS:
        raise ValueError(f"a table file is {2 * TABLE_WORDS} bytes, not {len(words)}")
    same = [w for point in identity for w in point]
    offsets = [max(-2048, min(2047, (w - s + 8) >> 4, (0xFFFF - s) >> 4)) & 0xFFF  # rounded, but never past 16 bits
               for (w,), s in zip(struct.iter_unpack("<H", words), same, strict=True)]
    out = bytearray()
    for a, b in zip(offsets[::2], offsets[1::2], strict=True):
        out += bytes([a & 0xFF, a >> 8 | (b & 15) << 4, b >> 4])
    return bytes(out)


def stock_identity(app: Path | None = None):
    """Stock's identity table, from the decompressed application (`calblock.py`)."""
    return calblock.identity(app or calblock.APP)


def with_tables(data: bytes, tables: dict, unit: int = 0, app: int = APP_ID) -> bytes:
    """`data` naming the tables {entry: packed table}, and no others. `unit` is checked for a copy in flash only."""
    if set(tables) - set(TABLE_AT):
        raise ValueError(f"a table: for {' or '.join(TABLE_AT)}; stock Vivid (Pleasing) takes none")
    mask = sum(1 << i for i, name in enumerate(TABLE_AT) if name in tables)
    crcs = [zlib.crc32(tables[name]) if name in tables else 0 for name in TABLE_AT]
    words = struct.pack("<IIII", *crcs, app if mask else 0, unit if mask else 0)
    return seal(data[:28] + struct.pack("<I", mask) + data[32:40] + words + data[56:])


def image(data: bytes, tables: dict) -> bytes:
    """The 64 KB copy: the block and each table it names, the rest erased."""
    out = bytearray(b"\xff" * COPY)
    out[: len(data)] = check(data)
    for i, (name, at) in enumerate(TABLE_AT.items()):
        if struct.unpack_from("<I", data, 28)[0] >> i & 1:
            packed = tables[name]
            if zlib.crc32(packed) != struct.unpack_from("<I", data, 40 + 4 * i)[0]:
                raise ValueError(f"{name}: not the table the block names")
            out[at : at + len(packed)] = packed
    return bytes(out)


def switch_bytes(names, strength: int | None = None) -> bytes:
    """(bits, strength) of switch names; "strength" is added when a strength is given."""
    unknown = set(names) - set(SWITCHES)
    if unknown:
        raise ValueError(f"the switches are: {', '.join(SWITCHES)}; not {sorted(unknown)}")
    bits = sum(SWITCHES[n] for n in set(names)) | (SWITCHES["strength"] if strength is not None else 0)
    if bits & SWITCHES["strength"] and strength not in STRENGTHS:
        raise ValueError(f"strength: {STRENGTHS.start}..{STRENGTHS.stop - 1}")
    return bytes([bits, strength or 0])


def switches_of(data: bytes, name: str) -> tuple[tuple[str, ...], int]:
    """(names, strength or 0) of the entry `name`."""
    at = SWITCHES_AT + 2 * ENTRIES.index(name)
    return tuple(n for n, bit in SWITCHES.items() if data[at] & bit), data[at + 1]


def with_switches(data: bytes, name: str, names, strength: int | None = None) -> bytes:
    at = SWITCHES_AT + 2 * ENTRIES.index(name)
    return seal(data[:at] + switch_bytes(names, strength) + data[at + 2 :])


def entry_at(name: str) -> int:
    return HEADER + ENTRIES.index(name) * ENTRY_BYTES


def entry(name: str, spec: dict) -> bytes:
    if "blend" in spec:
        raise ValueError(f"{name}: no blend in format 2; Reference zoned has its own rule")
    if name == "pleasing":
        if PLEASING_STOCK & set(spec):
            raise ValueError(f"pleasing: {sorted(PLEASING_STOCK)} stay stock Vivid's")
        spec = spec | {"contrast": 0}
    return format1.choice(spec) + format1.mode_curve(spec)


def seal(data: bytes) -> bytes:
    """`data` with its CRC made good."""
    return data[:12] + struct.pack("<I", zlib.crc32(data[CRC_FROM:])) + data[CRC_FROM:]


def crc_of(data: bytes) -> int:
    return struct.unpack_from("<I", data, 12)[0]


def block(spec: dict) -> bytes:
    unknown = set(spec) - set(ENTRIES) - {"sequence", "start", "looks", "unit"}
    if unknown:
        raise ValueError(f"unknown keys: {sorted(unknown)}")
    start, looks = spec.get("start", "stock"), spec.get("looks")
    if start not in START:
        raise ValueError(f"start: one of {sorted(START)}")
    if looks is not None and set(looks) != set(LOOKS):
        raise ValueError('looks: both "natural" and "lively"')
    entries = [spec.get(name, {}) for name in ENTRIES]
    switches = b"".join(switch_bytes(e.get("switches", ()), e.get("strength")) for e in entries)
    body = b"".join(entry(name, {k: v for k, v in e.items() if k not in SWITCH_KEYS | {"table"}})
                    for name, e in zip(ENTRIES, entries, strict=True))
    body += b"".join(format1.curve_of(looks[n]) for n in LOOKS) if looks else bytes(LENGTH - LOOKS_AT)
    head = struct.pack("<4sHHIII2B2x", MAGIC, VERSION, HEADER, LENGTH, 0, spec.get("sequence", 0), START[start], bool(looks))
    return check(seal((head.ljust(SWITCHES_AT, b"\0") + switches).ljust(HEADER, b"\0") + body))


def check(data: bytes) -> bytes:
    """`data` if it is a whole block with a good CRC. The value ranges are the packer's and the monitor's to check."""
    if len(data) != LENGTH or struct.unpack_from("<4sHHI", data) != (MAGIC, VERSION, HEADER, LENGTH):
        raise ValueError("not a format 2 block")
    if crc_of(data) != zlib.crc32(data[CRC_FROM:]):
        raise ValueError("the checksum is wrong")
    return data


def sector(data: bytes) -> bytes:
    return check(data).ljust(SECTOR, b"\xff")


def with_sequence(data: bytes, sequence: int) -> bytes:
    return seal(data[:16] + struct.pack("<I", sequence) + data[20:])


def with_start(data: bytes, start: str) -> bytes:
    return seal(data[:20] + bytes([START[start]]) + data[21:])


# ---- reading a stored copy back -------------------------------------------------------------------------------------------


def names_tables(data: bytes) -> tuple[str, ...]:
    mask = struct.unpack_from("<I", data, 28)[0]
    return tuple(name for i, name in enumerate(TABLE_AT) if mask >> i & 1)


def spec_of(data: bytes) -> dict:
    """What `block` makes `data` from, its tables left out."""
    names = {code: name for name, code in START.items()}
    if data[20] not in names:
        raise ValueError("no such start mode")
    spec = {"sequence": struct.unpack_from("<I", data, 16)[0], "start": names[data[20]]}

    def words(at: int) -> list[int]:
        return list(struct.unpack_from(f"<{format1.CURVE_POINTS}H", data, at))

    for name in ENTRIES:
        at = entry_at(name)
        flags, contrast, blend, peak = struct.unpack_from("<4H", data, at)
        curve, clip = struct.unpack_from("<HH", data, at + PROFILE_BYTES)
        one = {} if name == "pleasing" else {"contrast": contrast, "tone_peak": peak, "clip_nits": clip}
        if flags & format1.HAS_MATRIX:
            one["matrix"] = list(struct.unpack_from("<9h", data, at + 8))
        if flags & format1.HAS_TABLE:
            one["table_hex"] = data[at + 28 : at + 28 + format1.TABLE_BYTES].hex()
        if curve:
            one["curve"] = words(at + PROFILE_BYTES + 4)
        one["switches"], strength = switches_of(data, name)
        spec[name] = one | ({"strength": strength} if strength else {})
    if data[21]:
        spec["looks"] = {name: words(LOOKS_AT + 2 * format1.CURVE_POINTS * i) for i, name in enumerate(LOOKS)}
    return spec


def read_image(copy: bytes) -> tuple[bytes, dict]:
    """(block, {entry: packed table}) of a 64 KB copy, if every byte of it is what `block`, `with_tables` and `image` write,
    so that nothing else can hide in it: ranges, reserved words and padding included. 4 KB sectors that hold neither the
    block nor a table may be all 00 (this flash as it left the factory) or all ff. Else ValueError."""
    if len(copy) != COPY:
        raise ValueError(f"a copy is {COPY} bytes")
    data = check(copy[:LENGTH])
    tables = {name: copy[TABLE_AT[name] : TABLE_AT[name] + TABLE_BYTES] for name in names_tables(data)}
    app, unit = struct.unpack_from("<II", data, 48)
    if with_tables(block(spec_of(data)), tables, unit, app) != data:
        raise ValueError("the block, or a table it names, is not as the packer writes it")
    whole, used = image(data, tables), used_sectors(data)
    for at in range(0, COPY, SECTOR):
        held = copy[at : at + SECTOR]
        if held != whole[at : at + SECTOR] and (at in used or held != bytes(SECTOR)):
            raise ValueError(f"bytes at +{at:#x} that belong to neither the block nor a table")
    return data, tables


def used_sectors(data: bytes) -> tuple[int, ...]:
    """The 4 KB sectors of a copy that hold the block or a table it names."""
    spans = [(0, LENGTH), *((TABLE_AT[n], TABLE_AT[n] + TABLE_BYTES) for n in names_tables(data))]
    return tuple(sorted({at for a, b in spans for at in range(a // SECTOR * SECTOR, b, SECTOR)}))


def table_good(packed: bytes, identity) -> bool:
    """The monitor's rule for every point of a stored table."""
    raw = [v for a, b, c in struct.iter_unpack("3B", packed) for v in (a | (b & 15) << 8, b >> 4 | c << 4)]
    if len(raw) != TABLE_WORDS:
        return False
    for i, old in enumerate(identity):
        new = [s + (((v ^ 0x800) - 0x800) << 4) for s, v in zip(old, raw[3 * i : 3 * i + 3], strict=True)]
        if any(not 0 <= v <= 0xFFFF or (not s and v) for v, s in zip(new, old, strict=True)):
            return False
        far = [c for c in range(3) if abs(new[c] - old[c]) > POINT_LIMIT]
        if any(not (new[0] <= old[0] if c == 0 else 0x8000 <= new[c] <= old[c] if old[c] > 0x8000
                    else old[c] <= new[c] <= 0x8000) for c in far) or (far and not (_bright(old) and _bright(new))):
            return False
    return True


def _bright(point) -> bool:
    y, cb, cr = point[0] - 0x1000, point[1] - 0x8000, point[2] - 0x8000
    need = (POINT_BRIGHT - y) * 1024
    return all(max(r * cr, b * cb, -gr * cr - gb * cb) >= need for r, b, gr, gb in POINT_FACTORS)


def main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    spec = json.loads(args.spec.read_text())
    data = block(spec)
    files = {name: Path(spec[name]["table"]).read_bytes() for name in ENTRIES if "table" in spec.get(name, {})}
    identity = stock_identity() if files else None
    tables = {name: pack_table(words, identity) for name, words in files.items()}
    if tables:
        if "unit" not in spec:
            raise ValueError('with a table, "unit" (the fingerprint of this monitor, hex) is needed')
        data = with_tables(data, tables, int(spec["unit"], 16))
        args.out.write_bytes(image(data, tables))
        print(f"{args.out}: a {COPY} byte copy, block CRC {crc_of(data):08x}, tables: {', '.join(tables)}, "
              f"for {COPIES[0]:#x} or {COPIES[1]:#x}")
        return
    args.out.write_bytes(sector(data))
    print(f"{args.out}: {LENGTH} bytes used of a {SECTOR} byte sector, CRC {crc_of(data):08x}, for {COPIES[0]:#x} or {COPIES[1]:#x}")


if __name__ == "__main__":
    main(sys.argv[1:])
