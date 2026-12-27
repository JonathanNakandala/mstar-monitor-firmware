"""`fwtool calibration`: an image with one of the two stored copies of the HDR calibration, built offline, and the check
that such a copy holds nothing else. Data only: no code of ours or of stock is in it, and the live build of the Custom
menu checks it again before it uses it.

The layout, the packer and the reader are firmware/livecal/format2.py, loaded by its path as refit.py loads
flashfit. Only the sectors that hold the block or a table are written; the others stay as they are (zeros here).

A copy with a 3D table is made for one monitor: the block names the CRC-32 of the factory table in its EEPROM. That
number is per-unit data. It is taken from the EEPROM backup and never printed, logged or put into an error text.
"""

import importlib.util
import struct
import sys
import zlib
from pathlib import Path
from types import ModuleType

from . import layout
from .eeprom.manifest import Backup, BackupError

FORMAT2 = Path(__file__).resolve().parents[1] / "firmware" / "livecal" / "format2.py"
NAMES = ("a", "b")
FACTORY = "factory_tables"  # the EEPROM region whose CRC-32 is the monitor's fingerprint
IDENTITY_AT, IDENTITY_POINTS = 0x4007D8 - 0x203800, 4944  # stock's 3D table in the decompressed application
IDENTITY_USED = 17**3  # the other points are padding, all 0
SECTORS = range(0, layout.CALIBRATION_BYTES, layout.SECTOR)


class CalibrationError(Exception):
    pass


def format2() -> ModuleType:
    if found := sys.modules.get("fwtool_format2"):
        return found
    spec = importlib.util.spec_from_file_location("fwtool_format2", FORMAT2)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules["fwtool_format2"] = module
    return module


def identity(app: bytes) -> list[tuple[int, ...]]:
    """Stock's own 3D table, which a stored one is the difference from."""
    words = struct.unpack_from(f"<{3 * IDENTITY_POINTS}I", app, IDENTITY_AT)
    points = [words[i : i + 3] for i in range(0, len(words), 3)]
    if sum(any(p) for p in points) != IDENTITY_USED:
        raise CalibrationError("the application's own 3D table is not where it is expected")
    return points


def block_of(image: bytes, at: int) -> bytes:
    return image[at : at + layout.CALIBRATION_BYTES]


def blank(copy: bytes) -> bool:
    """Zeros or erased flash, sector by sector."""
    return all(copy[s : s + layout.SECTOR] in (bytes(layout.SECTOR), b"\xff" * layout.SECTOR) for s in SECTORS)


def problem(copy: bytes, app: bytes) -> str | None:
    """Why the 64 KB `copy` is not a calibration that the menu running on the decompressed application `app` would take
    whole, on the monitor it names. None: it is one, and every byte of it is accounted for."""
    f = format2()
    try:
        data, tables = f.read_image(copy)
        points = identity(app) if tables else []
    except (ValueError, struct.error, CalibrationError) as e:
        return str(e)
    if tables and struct.unpack_from("<I", data, 48)[0] != f.APP_ID:
        return "its tables were made for another application"
    if bad := [name for name, packed in tables.items() if not f.table_good(packed, points)]:
        return f"the 3D table of {', '.join(bad)} is too far from stock's"
    return None


def sequence(copy: bytes) -> int | None:
    """The sequence number of a copy the menu could use, else None. A damaged table does not matter here."""
    f = format2()
    try:
        return struct.unpack_from("<I", f.check(copy[: f.LENGTH]), 16)[0]
    except (ValueError, struct.error):
        return None


def newer(a: int, b: int) -> bool:
    """`a` wins over `b`, as keep.c compares them: a signed 32-bit difference."""
    return 0 < (a - b & 0xFFFFFFFF) < 1 << 31


def _unit(backup: Path) -> int:
    try:
        return zlib.crc32(Backup.load(backup).data(FACTORY))
    except (BackupError, OSError, KeyError) as e:
        raise CalibrationError(f"the EEPROM backup {backup} cannot be used: {e}") from e


def unit_problem(copy: bytes, backup: Path | None) -> str | None:
    """Why the tables in `copy` are not made for the monitor of the EEPROM backup. Names no number."""
    f = format2()
    data = f.check(copy[: f.LENGTH])
    if not f.names_tables(data):
        return None  # nothing in it belongs to one monitor
    if backup is None:
        return "give --eeprom-backup: the 3D tables belong to one monitor"
    try:
        same = struct.unpack_from("<I", data, 52)[0] == _unit(backup)
    except CalibrationError as e:
        return str(e)
    return None if same else "the 3D tables were made for another monitor than the one of the EEPROM backup"


def _at(name: str) -> int:
    if not layout.CALIBRATION_COPIES:
        raise CalibrationError("the layout policy has no calibration copies: nothing may be written there")
    return layout.CALIBRATION_COPIES[NAMES.index(name)]


def install(base: bytes, app: bytes, data: bytes, tables: dict[str, bytes], name: str, number: int, backup: Path,
            start: str | None = None) -> bytes:
    """`base` with the calibration in copy `name`. `data`: a format 2 block; `tables`: {entry: table file of 29,664
    bytes}; `number`: the sequence, above the other copy's; `start`: the mode after power-on, None keeps the block's."""
    at, f = _at(name), format2()
    try:
        points = identity(app)
        packed = {entry: f.pack_table(words, points) for entry, words in tables.items()}
        data = f.with_sequence(f.check(data), number)
        data = f.with_start(data, start) if start else data
        copy = f.image(f.with_tables(data, packed, _unit(backup) if packed else 0), packed)
    except (ValueError, KeyError, struct.error) as e:
        raise CalibrationError(f"not a calibration that can be stored: {e}") from e
    out, used = bytearray(base), f.used_sectors(copy[: f.LENGTH])
    for s in SECTORS:
        if s in used or not blank_sector(base, at + s):
            out[at + s : at + s + layout.SECTOR] = copy[s : s + layout.SECTOR]
    if reason := problem(block_of(bytes(out), at), app) or number_problem(bytes(out), at):
        raise CalibrationError(reason)
    return bytes(out)


def number_problem(image: bytes, at: int) -> str | None:
    """The copy just written must win over the other one, or it would lie there unused."""
    mine = sequence(block_of(image, at))
    for other in layout.CALIBRATION_COPIES:
        theirs = sequence(block_of(image, other))
        if other != at and theirs is not None and (mine is None or not newer(mine, theirs)):
            return f"the other copy has sequence {theirs}: this one needs a higher number to be used"
    return None


def blank_sector(image: bytes, at: int) -> bool:
    return image[at : at + layout.SECTOR] in (bytes(layout.SECTOR), b"\xff" * layout.SECTOR)


def erase(base: bytes, name: str) -> bytes:
    """`base` with copy `name` erased: every sector of it that is not blank already."""
    at, out = _at(name), bytearray(base)
    for s in range(at, at + layout.CALIBRATION_BYTES, layout.SECTOR):
        if not blank_sector(base, s):
            out[s : s + layout.SECTOR] = b"\xff" * layout.SECTOR
    if out == base:
        raise CalibrationError(f"copy {name} is blank already")
    return bytes(out)
