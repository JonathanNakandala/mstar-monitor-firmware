"""Two partition-table quirks seen on the Dell UP3218K images, tolerated instead of failing.

* placeholder row: address and length 0xCCCCCCCC and flag 0xCC (unused slot, filled with the erase-test byte). Ignored.
* header-carried length: the table length is 0xCCCCCCCC but the address is real; the partition starts with a 16-byte header
  (u32 BE stream length, flag byte, ..., the magic `12 34 56 78` in the last word) and its stream follows the header. It can
  sit after the trailer position, outside the packed chain, so it is kept apart from the normal partitions.

Only the table and the 16-byte header are read here. Pure functions, no I/O.
"""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mstarfw.core._pycontainers import Entry

UNSET = 0xCCCCCCCC
HEADER_LENGTH = 16
HEADER_MAGIC = bytes.fromhex("12345678")


def split(data: bytes, entries: list[Entry]) -> tuple[list[tuple[int, Entry]], list[dict[str, Any]]]:
    """(normal rows as (row index, entry), quirk records). A quirk record names its row and id for the INFO finding."""
    normal: list[tuple[int, Entry]] = []
    quirks: list[dict[str, Any]] = []
    for row, e in enumerate(entries):
        if e.length != UNSET and e.address != UNSET:
            normal.append((row, e))
            continue
        q: dict[str, Any] = {"row": row, "id": f"{e.ident:04x}", "table_address": e.address, "table_length": e.length, "flags": e.flags}
        hdr = data[e.address:e.address + HEADER_LENGTH] if e.address != UNSET and e.address + HEADER_LENGTH <= len(data) else b""
        if e.length == UNSET and len(hdr) == HEADER_LENGTH and hdr[12:] == HEADER_MAGIC:
            n = struct.unpack_from(">I", hdr)[0]
            q.update(kind="header-length", stream_at=e.address + HEADER_LENGTH, stream_length=n, header_flag=hdr[4],
                     end=e.address + HEADER_LENGTH + n, fits=e.address + HEADER_LENGTH + n <= len(data))
        elif e.address == UNSET and e.length == UNSET:
            q["kind"] = "placeholder"
        else:
            q["kind"] = "unset-length"
        quirks.append(q)
    return normal, quirks


def split_table_only(entries: list[Entry]) -> tuple[list[tuple[int, Entry]], list[dict[str, Any]]]:
    """`split` from the table rows alone, for callers that may not read a partition (`classify`): the same row rules, but the
    16-byte header is never read. A row whose length is the placeholder but whose address is real becomes kind `length-not-in-table`
    (its extent is unknown here); placeholders stay `placeholder`."""
    normal, quirks = split(b"", entries)
    for q in quirks:
        if q["kind"] == "unset-length" and q["table_address"] != UNSET and q["table_length"] == UNSET:
            q["kind"] = "length-not-in-table"
    return normal, quirks


def describe(q: dict[str, Any]) -> str:
    """One sentence for an INFO finding (names the row)."""
    if q["kind"] == "length-not-in-table":
        return (f"table row {q['row']} (id {q['id']}) at {q['table_address']:#x} has no length in the table (0xCCCCCCCC; the length sits in a "
                f"16-byte header that this metadata-only view does not read): extent unknown")
    if q["kind"] == "placeholder":
        return f"table row {q['row']} (id {q['id']}) is a placeholder row (address and length 0xCCCCCCCC, flag {q['flags']:#04x}): ignored"
    if q["kind"] == "header-length":
        return (f"table row {q['row']} (id {q['id']}) carries no length: the 16-byte header at {q['table_address']:#x} gives a stream of "
                f"{q['stream_length']} bytes at {q['stream_at']:#x}")
    return (f"table row {q['row']} (id {q['id']}) has the address {q['table_address']:#x} but no length, and there is no 16-byte header at that "
            "address: not a partition. No maker's file seen so far has such a row; a wrong rebuild can leave one [U]")
