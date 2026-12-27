#!/usr/bin/env python3
"""Stock's own 3D table, and the calibration block that holds one such table: build one from a cube, check one.

    poetry run python firmware/livecal/calblock.py build OUT --identity --contrast 75 --eeprom EEPROM.bin
    poetry run python firmware/livecal/calblock.py build OUT --test t1 --contrast 75 --factory FACTORY.bin
    poetry run python firmware/livecal/calblock.py build OUT --cube cal.cube --encoding ycbcr601 --contrast 75 --unit 1a2b3c4d
    poetry run python firmware/livecal/calblock.py check OUT
    poetry run python firmware/livecal/calblock.py fixtures DIR            (blocks for tests in the emulator)

Stock's table is read from your own firmware: put the decompressed application of a Dell UP2718Q file at
`private/aeon_main_app.bin`, or name it in the environment variable `DELL_APPLICATION`.

The output is the block as it sits at offset 0x2d00 of flash block 0xd00000 (copy A) or 0xd10000 (copy B). It is not a
flash image, and nothing here writes to a device. The three HDR modes of the custom menu's live build
use another block, see `format2.py`.
"""

import argparse
import datetime
import os
import struct
import zlib
from pathlib import Path

import lut3d

ROOT = Path(__file__).resolve().parents[2]

# The monitor's side holds the same numbers.
MAGIC = b"UCAL"
VERSION = 1
OFFSET = 0x2D00
HEADER = struct.Struct("<4sHHIIIII4B4BIIHH8H")
CRC_AT = 16
SECTION_CUBE = 1
POINTS = 4944
CUBE_BYTES = POINTS * 6
LIMIT = 0x3200
FLAG_TEST = 1
FACTORY_AT, FACTORY_BYTES = 0x8707, 0x0F8A
APP = Path(os.environ.get("DELL_APPLICATION") or ROOT / "private/aeon_main_app.bin")
APP_ID = 0xC927621C  # of the stock application a block belongs to; the monitor compares it
APP_BASE, IDENTITY_AT = 0x203800, 0x4007D8
# Deliberately wrong tables that show on the screen what an axis does.
TESTS = {"t1": "axis0", "t2-axis1": "axis1", "t2-axis2": "axis2", "t2-step": "step"}

Lattice = list[tuple[int, int, int]]


class CalError(Exception):
    pass


def identity(app: Path = APP) -> Lattice:
    """Stock's identity table, in the order its download takes it (the "bank order")."""
    if not app.is_file():
        raise CalError(f"{app} is missing: the decompressed application of a Dell UP2718Q firmware file (mstarfw extract)")
    data = app.read_bytes()
    words = struct.unpack_from(f"<{POINTS * 3}I", data, IDENTITY_AT - APP_BASE)
    found = [words[i : i + 3] for i in range(0, len(words), 3)]
    if sum(any(p) for p in found) != lut3d.POINTS**3:
        raise CalError("the application's identity table is not where it is expected")
    return found


def grid(point: tuple[int, int, int]) -> tuple[int, ...]:
    return tuple(round((v - lut3d.FLOOR) * 16 / span) for v, span in zip(point, lut3d.SPANS, strict=True))


def test_table(name: str, stock: Lattice, level: int = 8) -> Lattice:
    """A deliberately wrong table."""
    kind = TESTS[name]
    out = []
    for point in stock:
        w = list(point)
        if w[0]:
            if kind == "axis0":
                w[0] = w[0] * 4 // 5
            elif kind == "step":
                if grid(point)[0] >= level:
                    w[0] -= 0x1000
            else:
                axis = 1 if kind == "axis1" else 2
                w[axis] = 0x8000 + int((w[axis] - 0x8000) * 4 / 5)  # C's division, towards zero
        out.append(tuple(w))
    return out


def read_cube(path: Path) -> tuple[int, list[tuple[float, ...]]]:
    """An Adobe/Resolve .cube: size and RGB rows, red the fastest."""
    size, rows = 0, []
    for line in path.read_text().splitlines():
        words = line.split()
        if not words or words[0].startswith("#") or words[0] == "TITLE":
            continue
        if words[0] == "LUT_3D_SIZE":
            size = int(words[1])
        elif words[0] in ("DOMAIN_MIN", "DOMAIN_MAX"):
            if [float(v) for v in words[1:]] != [0.0 if words[0] == "DOMAIN_MIN" else 1.0] * 3:
                raise CalError("only the domain 0..1 is supported")
        else:
            rows.append(tuple(float(v) for v in words))
    if size < 2 or len(rows) != size**3 or any(len(r) != 3 for r in rows):
        raise CalError("not a 3D .cube file")
    return size, rows


def sample(size: int, rows: list, rgb: list[float]) -> list[float]:
    base, part = [], []
    for v in rgb:
        t = min(max(v, 0.0), 1.0) * (size - 1)
        base.append(min(int(t), size - 2))
        part.append(t - base[-1])
    out = [0.0, 0.0, 0.0]
    for corner in range(8):
        step = [(corner >> a) & 1 for a in range(3)]
        weight = 1.0
        for bit, f in zip(step, part, strict=True):
            weight *= f if bit else 1 - f
        r, g, b = (base[a] + step[a] for a in range(3))
        for c, value in enumerate(rows[r + size * (g + size * b)]):
            out[c] += weight * value
    return out


def from_cube(path: Path, encoding: str, stock: Lattice) -> Lattice:
    """The correction of an RGB cube applied as a difference on the LUT's own axes, so that an identity cube gives
    exactly stock's table, points outside the RGB gamut included."""
    size, rows = read_cube(path)
    out = []
    for point in stock:
        if not point[0]:
            out.append((0, 0, 0))
            continue
        rgb = lut3d._from_axes(point, encoding)
        new = sample(size, rows, [v / lut3d.FULL for v in rgb])
        before = lut3d._to_axes(rgb, encoding)
        after = lut3d._to_axes([v * lut3d.FULL for v in new], encoding)
        out.append(tuple(min(max(round(w + a - b), 0), 0xFFFF) for w, a, b in zip(point, after, before, strict=True)))
    return out


def deviation(cube: Lattice, stock: Lattice) -> int:
    worst = 0
    for new, old in zip(cube, stock, strict=True):
        for a, b in zip(new, old, strict=True):
            if not b and a:
                raise CalError("a padding entry is not zero")
            worst = max(worst, abs(a - b))
    return worst


def fingerprint(factory: bytes) -> int:
    if len(factory) != FACTORY_BYTES:
        raise CalError(f"the factory table is {FACTORY_BYTES} bytes")
    return zlib.crc32(factory)


def crc_of(block: bytes) -> int:
    return zlib.crc32(block[CRC_AT + 4 :], zlib.crc32(block[:CRC_AT]))


def pack(cube: Lattice, *, app: int, unit: int, contrast: int, sequence: int = 1, uniformity: int = 0, preset: int = 0,
         inputs: int = 0xF, encoding: int = 0, full_range: int = 0, flags: int = 0, date: int = 0,
         meter: str = "") -> bytes:
    body = b"".join(struct.pack("<3H", *point) for point in cube)
    if len(body) != CUBE_BYTES:
        raise CalError(f"a cube has {POINTS} entries")
    head = HEADER.pack(MAGIC, VERSION, HEADER.size, len(body), sequence, 0, app, unit, 0, preset, contrast, uniformity,
                       inputs, encoding, full_range, flags, date, zlib.crc32(meter.encode()), 1, 0,
                       SECTION_CUBE, CUBE_BYTES, 0, 0, 0, 0, 0, 0)
    crc = crc_of(head + body)
    return head[:CRC_AT] + struct.pack("<I", crc) + head[CRC_AT + 4 :] + body


def parse(block: bytes, stock: Lattice) -> dict:
    """The firmware's checks of the block itself (not of the monitor's state). Raises CalError."""
    if len(block) < HEADER.size + CUBE_BYTES or block[:4] != MAGIC:
        raise CalError("not a calibration block")
    f = HEADER.unpack_from(block)
    names = ("magic", "version", "header_bytes", "body_bytes", "sequence", "crc", "app", "unit", "mode", "preset",
             "contrast", "uniformity", "inputs", "encoding", "range", "flags", "date", "meter", "sections", "reserved",
             "section_type", "section_bytes")
    head = dict(zip(names, f, strict=False))
    if (head["version"], head["header_bytes"], head["body_bytes"], head["sections"], head["section_type"],
            head["section_bytes"], head["mode"]) != (VERSION, HEADER.size, CUBE_BYTES, 1, SECTION_CUBE, CUBE_BYTES, 0):
        raise CalError("version, sections or mode this code cannot read")
    body = block[HEADER.size : HEADER.size + CUBE_BYTES]
    if head["crc"] != crc_of(block[: HEADER.size] + body):
        raise CalError("CRC")
    cube = [struct.unpack_from("<3H", body, 6 * i) for i in range(POINTS)]
    head["deviation"] = deviation(cube, stock)
    if head["deviation"] > LIMIT:
        raise CalError(f"too far from identity: {head['deviation']:#x} > {LIMIT:#x}")
    head.pop("magic")
    return head


def fixtures(out: Path, app: Path) -> None:
    """Blocks for tests in the emulator, whose settings memory is empty."""
    stock = identity(app)
    unit = fingerprint(b"\xff" * FACTORY_BYTES)
    mild = [(p[0] * 49 // 50, p[1], p[2]) for p in stock]
    other = [(p[0] * 24 // 25, p[1], p[2]) for p in stock]
    common = {"app": APP_ID, "unit": unit, "contrast": 75}
    blocks = {"mild": pack(mild, **common, sequence=2), "other": pack(other, **common, sequence=3),
              "identity": pack(stock, **common)}
    for name in ("t1", "t2-axis1", "t2-axis2", "t2-step"):
        blocks[name] = pack(test_table(name, stock), **common, flags=FLAG_TEST)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in blocks.items():
        (out / f"{name}.blk").write_bytes(data)
    print(f"{out}: {', '.join(sorted(blocks))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app", type=Path, default=APP, help="the decompressed application (identity table)")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("build")
    make.add_argument("out", type=Path)
    source = make.add_mutually_exclusive_group(required=True)
    source.add_argument("--identity", action="store_true")
    source.add_argument("--test", choices=sorted(TESTS))
    source.add_argument("--cube", type=Path)
    make.add_argument("--encoding", choices=lut3d.ENCODINGS, help="of the table's axes, for --cube; measured: ycbcr601")
    make.add_argument("--step-level", type=int, default=8, choices=range(1, 17))
    unit = make.add_mutually_exclusive_group(required=True)
    unit.add_argument("--eeprom", type=Path, help="a full settings memory image of this monitor")
    unit.add_argument("--factory", type=Path, help=f"its {FACTORY_BYTES} bytes from {FACTORY_AT:#x}")
    unit.add_argument("--unit", type=lambda v: int(v, 16), help="the fingerprint, hex")
    make.add_argument("--contrast", type=int, required=True, choices=range(101), metavar="0..100")
    make.add_argument("--uniformity", type=int, default=0, choices=(0, 1))
    make.add_argument("--preset", type=int, default=0)
    make.add_argument("--sequence", type=int, default=1, help="of two good copies the higher one wins")
    make.add_argument("--meter", default="", help="meter and correction file, kept as a CRC")
    check = commands.add_parser("check")
    check.add_argument("block", type=Path)
    commands.add_parser("fixtures").add_argument("out", type=Path)
    args = parser.parse_args()

    if args.command == "fixtures":
        fixtures(args.out, args.app)
        return
    stock = identity(args.app)
    if args.command == "check":
        print("\n".join(f"{name}: {value}" for name, value in parse(args.block.read_bytes(), stock).items()))
        return
    if args.cube and not args.encoding:
        parser.error("--cube needs --encoding")
    if args.cube:
        cube = from_cube(args.cube, args.encoding, stock)
    else:
        cube = test_table(args.test, stock, args.step_level) if args.test else stock
    print_unit = args.unit
    if args.eeprom:
        print_unit = fingerprint(args.eeprom.read_bytes()[FACTORY_AT : FACTORY_AT + FACTORY_BYTES])
    elif args.factory:
        print_unit = fingerprint(args.factory.read_bytes())
    block = pack(cube, app=APP_ID, unit=print_unit, contrast=args.contrast, sequence=args.sequence,
                 uniformity=args.uniformity, preset=args.preset, meter=args.meter,
                 encoding=lut3d.ENCODINGS.index(args.encoding) if args.encoding else 0,
                 flags=FLAG_TEST if args.test else 0, date=int(datetime.date.today().strftime("%Y%m%d")))
    parse(block, stock)  # what the monitor would refuse is not written
    args.out.write_bytes(block)
    print(f"{args.out}: {len(block)} bytes, for offset {OFFSET:#x} of its flash block")


if __name__ == "__main__":
    main()
