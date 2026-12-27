"""Which parts of the start-up area (boot code, standby program, partition table) the reading commands may search.

The standby program lies in banks of 64 KiB, and a key area lies inside a bank. A bank is searched only where the
protected-domain data records the key area of that bank, for this file (by its hash) or for its layout
(`protected_layout.match`); the recorded range is left out, with the margin it was recorded with. A bank without a record stays
closed as a whole, and so does the whole start-up area of a file without any record. A record that only says "somewhere in
here" (tag [U]) opens nothing.

This is about reading. Changing, building and flashing do not use it. Places only: nothing here reads the area.
"""

from __future__ import annotations

from typing import NamedTuple

from mstarfw import protected, protected_layout
from mstarfw.classification import TableRead
from mstarfw.core import containers
from mstarfw.core.io import sha256
from mstarfw.image import layout as layout_mod

BANK = 0x10000
FIRST = 0x10080  # the code of bank 0, for a descriptor at 0x10000
SHIFTS = (0, 0x1000)  # LG and Samsung keep descriptor and banks 0x1000 further on
KEY_ROLE = "pm-key-range"
CLOSED_ALL = "boot code and standby program: mostly ordinary code, closed whole because no key area is recorded for this file"
CLOSED_BANK = "standby program bank {}: mostly ordinary code, closed whole because no key area is recorded for it"
CLOSED_VERSION = "standby program: mostly ordinary code, closed whole because its key area is recorded only for other versions of this monitor"
KEY_AREA = "key area of the standby program"
SOMEWHERE = "standby program: its key area lies somewhere in here, the exact place is not known"


class Closed(NamedTuple):
    start: int
    end: int
    what: str
    certain: bool  # the record was read from the code ([C]), not inferred


def records(ranges: list[protected.Range]) -> list[protected.Range]:
    """The recorded key areas of the standby program, those of unknown extent ([U]) among them."""
    return [r for r in ranges if r.domain == "hdcp" and r.space == "flash" and r.role == KEY_ROLE and r.start is not None and r.end is not None]


def ranges_of(digest: str, table: TableRead | None = None, data: bytes | None = None) -> list[protected.Range]:
    """The recorded ranges of a file: listed by its hash, or by its layout (from its table, or from the whole file)."""
    _, ranges, basis = protected.ranges_for_image(digest)
    if basis == "image":
        return ranges
    if table is not None:
        return protected_layout.match_table(table.table_at, table.entries)[1]
    return protected_layout.match(data)[1] if data is not None else []


def windows(prefix: int) -> list[tuple[int, int]]:
    """The standby banks (code only) before the partition table; empty when the layout is not one that is understood."""
    shift = (prefix - 0x80) % BANK
    if shift not in SHIFTS or prefix <= FIRST + shift:
        return []
    return [(a, min(a + BANK, prefix)) for a in range(FIRST + shift, prefix, BANK)]


def unlisted_version(data: bytes) -> list[Closed]:
    """The standby banks of a file without any record that looks like another version of a listed monitor. For the commands that
    read the standby program of an unknown monitor: here it is known that there is a key area, but not where."""
    lay = layout_mod.scan(data)
    if lay.prefix is None or not protected_layout.other_version(lay.table_at, lay.entries) or records(ranges_of(sha256(data), data=data)):
        return []
    return [Closed(a, b, CLOSED_VERSION, False) for a, b in windows(lay.prefix)]


def merged(found: list[protected.Range]) -> list[Closed]:
    out: list[Closed] = []
    for r in sorted(found, key=lambda r: (r.start or 0, r.end or 0)):
        lo, hi, certain = r.start or 0, r.end or 0, r.tag == "[C]"
        if out and lo <= out[-1].end:
            out[-1] = Closed(out[-1].start, max(out[-1].end, hi), KEY_AREA, out[-1].certain or certain)
        else:
            out.append(Closed(lo, hi, KEY_AREA if certain else f"probably the {KEY_AREA}", certain))
    return out


def closed(prefix: int, ranges: list[protected.Range]) -> list[Closed]:
    """The closed places of `[0, prefix + 0x3800)`. Everything between them may be searched."""
    whole = [Closed(0, prefix + containers.PREFIX_LENGTH, CLOSED_ALL, False)]
    known = [r for r in records(ranges) if r.tag != "[U]"]
    banks = windows(prefix)
    if not known or not banks or any(not any(a <= (r.start or 0) and (r.end or 0) <= b for a, b in banks) for r in known):
        return whole
    out: list[Closed] = []
    for n, (a, b) in enumerate(banks):
        inside = [r for r in known if a <= (r.start or 0) < b]
        out += merged(inside) if inside else [Closed(a, b, CLOSED_BANK.format(n), False)]
    return out


def bank_gaps(prefix: int, ranges: list[protected.Range]) -> list[Closed]:
    """The standby banks 0 and 1 that stay closed though the other one is open: KTC M27P20P and Cooler Master GP27U, bank 1."""
    places = dict.fromkeys(a for a, _ in windows(prefix)[:2])
    return [c for c in closed(prefix, ranges) if c.start in places and c.what.startswith("standby program bank")]
