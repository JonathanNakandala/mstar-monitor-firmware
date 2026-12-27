"""Read an image for `mstarfw board new` without reading what may hold keys.

An image of an unknown board has no protected-area file, and unknown means protected. So the file is never read whole:

* the partition table is found by looking at eight bytes at a time, at sector starts;
* partitions with a protected id (the family-neutral rule) are never read;
* the area between the image descriptor and the program (the 8051 standby code, where its key blob sits) is never read,
  apart from the descriptor words;
* partitions are only opened when the table layout is that of an image listed in the protected-area data;
* for such a layout, the listed hdcp ranges are not read either.

What is read: the boot loader, the table, the descriptor, the compressed application and, for a known layout, the other
partitions. `SafeImage.data` has zeros wherever nothing was read.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw import protected, protected_layout
from mstarfw.core import containers
from mstarfw.core._pycontainers import LOAD_ADDRESSES
from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.image import layout as layout_mod

SECTOR = 0x1000
TABLE_SEARCH = 0x100000  # the table is looked for in the first MiB
BOOT_LIMIT = 0x20000  # the boot loader ends at the descriptor, never later than this
DESCRIPTOR_PLACES = (0x10000, 0x11000, 0x20000)  # where the boards so far have it
MAX_SIZE = 64 << 20
# Protected ids on top of the union of the protected-area files: the other Secure R2 slots and key or settings slots.
MORE_PROTECTED = (0x0107, 0x0108, 0x010A)
# 0810/0820 (UP3218K: 0811/0821) are released OSD partitions on the Dell layouts only.
OSD_SLOTS = (0x0810, 0x0811, 0x0820, 0x0821)


@dataclass
class SafeImage:
    size: int
    data: bytes  # zeros where nothing was read
    table_at: int
    prefix: int
    descriptor_at: int | None
    desc: tuple[int, ...] | None
    entries: list[containers.Entry]
    known_layout: tuple[str, ...]  # names of listed images with this table layout
    boot_end: int
    app: tuple[int, int]  # [start, end) of the compressed application as read
    open_parts: list[containers.Entry] = field(default_factory=list)
    not_read: list[dict] = field(default_factory=list)


def protected_ids(layout_of: tuple[str, ...] = ()) -> frozenset[int]:
    """Ids never read. `layout_of`: names of the listed images that have this image's table layout."""
    dell = bool(layout_of) and all(n.lower().startswith(("dell-up", "up2718q")) for n in layout_of)
    return protected.hdcp_partition_ids() | frozenset(MORE_PROTECTED) | (frozenset() if dell else frozenset(OSD_SLOTS))


def _at(f, offset: int, length: int) -> bytes:
    f.seek(offset)
    out = bytearray()
    while len(out) < length:
        got = f.read(length - len(out))
        if not got:
            break
        out += got
    return bytes(out)


def _find_table(f, size: int) -> int:
    magic = containers.TABLE_MAGIC
    for sector in range(0, min(size, TABLE_SEARCH), SECTOR):
        for at in (sector + 0x80, sector):
            if _at(f, at, len(magic)) == magic:
                return at
    raise FormatError("no MStar partition table at a sector start in the first MiB: not an image this can read")


def _find_descriptor(f, prefix: int) -> int | None:
    """Only where a descriptor has been seen, or below the 8051 code: its area is not searched through."""
    for at in (*DESCRIPTOR_PLACES, *range(SECTOR, DESCRIPTOR_PLACES[0], SECTOR)):
        if at < prefix and _at(f, at, 8) in [struct.pack("<II", prefix, load) for load in LOAD_ADDRESSES]:
            return at
    return None


def _span(e: containers.Entry, entries: list[containers.Entry], size: int) -> tuple[int, int]:
    """[start, end) of a partition; a row without a length reaches to the next partition (everything it could be)."""
    if e.length:
        return e.address, min(e.address + e.length, size)
    later = [x.address for x in entries if x.address > e.address]
    return e.address, min(later, default=size)


def _what(ident: int, records: dict[str, protected.Range]) -> str:
    """What the partition is, as far as the records of this layout tell."""
    from mstarfw.image import leftout

    return leftout.partition_words(ident, records.get(f"{ident:04x}"))[0]


def _subtract(lo: int, hi: int, holes: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out, at = [], lo
    for a, b in sorted(holes):
        if b <= at or a >= hi:
            continue
        if a > at:
            out.append((at, min(a, hi)))
        at = max(at, b)
    if at < hi:
        out.append((at, hi))
    return out


def read(path: str | Path) -> SafeImage:
    """FormatError when there is no partition table; nothing outside the list in the module text is read."""
    path = Path(path)
    size = path.stat().st_size
    if size > MAX_SIZE:
        raise FormatError(f"{path}: {size} bytes is too large for a flash image")
    buf = bytearray(size)
    with open(path, "rb", buffering=0) as f:
        if _at(f, 0, 4) == b"PK\x03\x04":
            raise FormatError(f"{path} is a ZIP: unpack the firmware file first")
        table_at = _find_table(f, size)
        prefix = table_at - containers.TABLE_OFFSET_IN_PREFIX
        if prefix < 0:
            raise FormatError("partition table too close to the start")
        head = _at(f, table_at, 14)
        count = struct.unpack_from(">H", head, 12)[0] if len(head) == 14 else 0
        if not 0 < count <= layout_mod.MAX_TABLE_ENTRIES:
            raise FormatError(f"partition table at {table_at:#x}: {count} entries")
        table = _at(f, table_at, 14 + 11 * count)
        buf[table_at : table_at + len(table)] = table
        entries = [e for e in containers.partition_entries(bytes(buf), table_at) if e.address < size]
        descriptor_at = _find_descriptor(f, prefix)
        desc = None
        if descriptor_at is not None:
            words = _at(f, descriptor_at, 48)
            buf[descriptor_at : descriptor_at + len(words)] = words
            desc = struct.unpack("<12I", words) if len(words) == 48 else None
        _, ranges, images = protected_layout.match(bytes(buf))
        ids = protected_ids(tuple(i.name for i in images))
        holes, not_read = [], []
        records = {r.id: r for r in ranges if r.kind == "partition" and r.domain == "hdcp"}
        for e in entries:
            if e.ident in ids:
                lo, hi = _span(e, entries, size)
                holes.append((lo, hi))
                not_read.append({"from": lo, "to": hi, "why": f"partition {e.ident:04x}: protected id ({_what(e.ident, records)})"})
        for r in ranges:
            if r.space == "flash" and r.domain == "hdcp":
                lo, hi = r.span(size)
                holes.append((lo, min(hi, size)))
                if r.kind == "partition" and any(e.ident in ids and f"{e.ident:04x}" == r.id for e in entries):
                    continue  # reported by its number above
                not_read.append({"from": lo, "to": min(hi, size), "why": f"{r.id}: listed hdcp range of this layout"})
        boot_end = min(descriptor_at if descriptor_at is not None else 0x10000, BOOT_LIMIT, size)
        if prefix > boot_end:
            holes.append((boot_end, prefix))
            not_read.append({"from": boot_end, "to": prefix, "why": "8051 standby code and key area"})
        start = prefix + containers.PREFIX_LENGTH
        end = desc[3] if desc and start < desc[3] <= size else min((e.address for e in entries if e.address > start), default=size)
        wanted = [(0, boot_end), (prefix, min(end, size))]
        open_parts = []
        for e in entries:
            if e.ident in ids:
                continue
            lo, hi = _span(e, entries, size)
            if images and e.length:
                open_parts.append(e)
                wanted.append((lo, hi))
            else:
                not_read.append({"from": lo, "to": hi, "why": f"partition {e.ident:04x}: layout not listed, so it may be protected"})
        for lo, hi in wanted:
            for a, b in _subtract(lo, hi, holes):
                buf[a:b] = _at(f, a, b - a)
    if descriptor_at is None:
        not_read.append({"from": None, "to": None, "why": "no image descriptor found"})
    return SafeImage(size, bytes(buf), table_at, prefix, descriptor_at, desc, entries, tuple(sorted(i.name for i in images)),
                     boot_end, (start, end), open_parts, sorted(not_read, key=lambda r: r["from"] or 0))


__all__ = ["MORE_PROTECTED", "MstarfwError", "SafeImage", "protected_ids", "read"]
