"""Which regions of an image that is not listed `rawstrings` reads (and `classify` calls open): the head, the application and
every partition whose id is not protected or sealed. Table rows only; nothing is read here."""

from __future__ import annotations

import re

from mstarfw import classification as cl
from mstarfw import protected
from mstarfw.image import inputchip
from mstarfw.image.access import CLOSED_WHY, NEVER_OPEN

NOTE = ("not a listed image: read for exploration. The boot code and 8051 standby program area and the protected partitions "
                "are not read")


def _closed_ids() -> frozenset[int]:
    return protected.hdcp_partition_ids() | NEVER_OPEN


def closed_cuts(tr: cl.TableRead, menus: frozenset[int] = frozenset()) -> list[tuple[int, int]]:
    """Where the protected and sealed partitions of an unlisted image lie (table rows only), but for those in `menus`. A row
    without a length closes everything from its address on."""
    ids = _closed_ids() - menus
    out = [(e.address, e.address + e.length) for e in tr.entries if e.ident in ids]
    return out + [(q["table_address"], tr.size) for q in tr.quirks if q["kind"] == "length-not-in-table" and int(q["id"], 16) in ids]


def exploring(r: cl.Region) -> str | None:
    """Why a region of an unlisted image is not read for exploration, or None."""
    if r.id == "boot-area":
        return "boot code and 8051 standby program"
    if r.id == "d000":
        return "end marker"
    if r.id in ("aeon-head-and-table", "application-and-gap"):
        return None
    if not re.fullmatch(r"[0-9a-f]{4}", r.id) or r.end is None:
        return "not a partition with a known extent"
    ident = int(r.id, 16)
    if ident == inputchip.IDENT:
        return f"{inputchip.PROBABLY}: {CLOSED_WHY}"
    return CLOSED_WHY if ident in _closed_ids() else None
