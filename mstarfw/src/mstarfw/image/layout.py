"""Tolerant structural scan of an image: where the table, descriptor, partitions and trailer are.

Unlike `containers.parse_image` this never raises: it reports what it found and records findings (`notes`) for what
it could not find, so `lint` and `flashplan` can work on damaged images. `FirmwareImage.layout()` returns the same
structure for a parsed image. Constants shared by lint, flashplan and the edit guards live here.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from mstarfw.core import containers, tablequirks
from mstarfw.core.errors import MstarfwError

FLASH_SIZE = 16 * 1024 * 1024  # MX25L12835F [C JEDEC C2 20 18; part number I]
SECTOR = 4096
WRITE_FLOOR = 0x30000  # never write below this
SECURE_R2 = 0x0109
SIGNED_END = 0x2C2264  # the updater's ECDSA covers [0, 0x2c2264) [C]

# The table area is PREFIX_LENGTH - TABLE_OFFSET_IN_PREFIX bytes: 14 header bytes plus 11 per entry, so at most 557 entries fit [C]. Samsung G5 images
# carry 64 and 68 real entries (packed, terminator where the count says), so the old "< 64" bound was a false FAIL.
MAX_TABLE_ENTRIES = (containers.PREFIX_LENGTH - containers.TABLE_OFFSET_IN_PREFIX - 14) // 11
LARGE_TABLE = 32  # above this, a WARN (unusual, not wrong)

OK, INFO, WARN, FAIL = "ok", "info", "warn", "fail"


@dataclass
class Layout:
    """What the tolerant scan found (None where it could not). `notes` are (level, code, message, tag) tuples."""

    table_at: int | None = None
    prefix: int | None = None
    descriptor_at: int | None = None
    desc: tuple[int, ...] | None = None
    entries: list[containers.Entry] = field(default_factory=list)
    quirks: list[dict] = field(default_factory=list)  # tolerated table rows (placeholders, header-carried lengths)
    trailer_at: int | None = None
    notes: list[tuple[str, str, str, str]] = field(default_factory=list)

    @property
    def boot_range(self) -> tuple[int, int] | None:
        """[start, end) the loader's CRC covers."""
        return None if self.desc is None else (self.desc[0], self.desc[3])


def scan(data: bytes) -> Layout:
    lay = Layout()
    add = lambda *n: lay.notes.append(n)  # noqa: E731
    try:
        lay.table_at = containers.find_table(data)
        lay.prefix = lay.table_at - containers.TABLE_OFFSET_IN_PREFIX
        if lay.prefix < 0:
            raise MstarfwError("partition table too close to the start")
    except MstarfwError as e:
        add(FAIL, "table-magic", f"partition table magic not found or misplaced: {e}", "[C]")
        return lay
    count = struct.unpack_from(">H", data, lay.table_at + 12)[0] if lay.table_at + 14 <= len(data) else 0
    add(OK, "table-magic", f"partition table magic at {lay.table_at:#x} (prefix {lay.prefix:#x}), {count} entries", "[C]")
    try:
        lay.descriptor_at = containers.find_descriptor(data, lay.prefix)
        lay.desc = struct.unpack_from("<12I", data, lay.descriptor_at)
    except (MstarfwError, struct.error) as e:
        add(FAIL, "descriptor", f"image descriptor not found: {e}", "[C]")
        return lay
    if 0 < count <= MAX_TABLE_ENTRIES and lay.table_at + 14 + 11 * count <= len(data):
        rows = containers.partition_entries(data, lay.table_at)  # count and bounds were checked above
        normal, lay.quirks = tablequirks.split(data, rows)
        lay.entries = [e for _, e in normal]
        for q in lay.quirks:
            damaged = q["kind"] == "unset-length"  # an address without a length: no maker's file has such a row, a wrong build does
            add(WARN if damaged else INFO, f"table-row-{q['row']}", tablequirks.describe(q), "[C]" if not damaged else "[U]")
        if count > LARGE_TABLE:
            add(WARN, "table-count", f"unusually large partition table: {count} entries (capacity {MAX_TABLE_ENTRIES})", "[I]")
    else:
        add(FAIL, "table-count", f"partition count {count} exceeds the table area capacity ({MAX_TABLE_ENTRIES}) or the image", "[C]")
    lay.trailer_at = lay.desc[8]
    return lay
