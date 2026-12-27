"""Raw banked 8051 flash images (older MStar all-in-one scalers): recognised, described, never parsed as an MStar container.

Such an image has no partition table, no image descriptor and no MStar trailer. It is a plain 8051 code image of N windows of
64 KiB (Keil-style code banking); every window begins with the same common area (reset vector, interrupt vectors, the shared
code), then the banked code differs. Detection is by structure only, so it never reports a descriptor for such a file.

All facts here are read from the file's own bytes (offsets, sizes, vector targets, a few identifying ASCII strings); the
meaning of a bank number or a register is not decided here [U].
"""

from __future__ import annotations

import re
from typing import Any

BANK = 0x10000
MIN_SIZE, MAX_SIZE = 2 * BANK, 1 << 20  # at least two windows; a megabyte keeps 16 MiB MStar dumps out
COMMON_MIN = 0x100  # every window must begin with at least this many identical bytes
PART_TABLE_MAGIC = bytes.fromhex("54454c0958336900")  # the MStar partition table magic: its presence means "not raw 8051"
VECTORS = (("reset", 0x00), ("int0", 0x03), ("timer0", 0x0B), ("int1", 0x13), ("timer1", 0x1B), ("serial", 0x23), ("0x2b", 0x2B))
NOTE = "raw 8051 flash image, no MStar descriptor"


def _common_head(data: bytes, banks: int) -> int:
    """Length of the prefix that every 64 KiB window shares with window 0."""
    first = data[:BANK]
    n = BANK
    for i in range(1, banks):
        w = data[i * BANK : (i + 1) * BANK]
        k = 0
        while k < n and w[k] == first[k]:
            k += 1
        n = k
    return n


def detect(data: bytes) -> bool:
    """True for a file of 2..16 windows of 64 KiB that starts with an 8051 LJMP and whose windows share their first bytes."""
    n = len(data)
    if not MIN_SIZE <= n <= MAX_SIZE or n % BANK or data[0] != 0x02 or PART_TABLE_MAGIC in data:
        return False
    head = data[:COMMON_MIN]
    if head.count(0xFF) > COMMON_MIN // 2:
        return False
    return all(data[i * BANK : i * BANK + COMMON_MIN] == head for i in range(1, n // BANK))


def _vector(data: bytes, at: int) -> str:
    if data[at] == 0x02:
        return f"LJMP {int.from_bytes(data[at + 1 : at + 3], 'big'):#06x}"
    return "erased" if data[at] == 0xFF else "code"


def _string(data: bytes, pat: bytes) -> dict[str, Any] | None:
    m = re.search(pat, data)
    return {"offset": m.start(), "text": m.group().decode("ascii")} if m else None


def describe(data: bytes) -> dict[str, Any] | None:
    """Structural facts of a raw 8051 image, or None when `data` is not one. JSON-serialisable; offsets are file offsets."""
    if not detect(data):
        return None
    banks = len(data) // BANK
    common = _common_head(data, banks)
    last = [i * BANK + len(data[i * BANK : (i + 1) * BANK].rstrip(b"\xff")) for i in range(banks)]
    bank0 = data[:BANK]
    ids = {k: v for k, v in (("model_string", _string(bank0, rb"XPS \d{4}")), ("part_string", _string(bank0, rb"HH\d{9}[A-Z]"))) if v}
    api = sorted({m.group().decode() for m in re.finditer(rb"ms[A-Z][A-Za-z0-9]+_[A-Za-z0-9_]+\(", data)})
    return {
        "note": NOTE,
        "windows": banks,
        "window_size": BANK,
        "common_head": common,
        "window_ends": last,
        "last_non_erased": max(last) - 1,
        "vectors": {name: _vector(data, at) for name, at in VECTORS},
        "ids": ids,
        "debug_api_names": len(api),
    }

