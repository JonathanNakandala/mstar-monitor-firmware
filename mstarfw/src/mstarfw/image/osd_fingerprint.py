"""The fingerprint of the released OSD resource partitions 0817 (bitmaps) and 0827 (strings).

On KTC M27P20P, GP27U, Dough and LG 28MQ780 these two ids were released as class G5 general, READ-SIDE only, by image
fingerprint plus a structural check and not by id alone. The image part of the fingerprint is the listed image record (or a
table-identical image); this module is the partition part, in two steps so that an unmatched payload is never opened:

* `gate` looks at table metadata only (length, compressed flag): a partition with another length or flag is never read.
* `verify` is applied to the inflated bytes after a read: trailer-free structure only (MST magic, header size 0x42+5n and
  20 entries for 0817; 2 languages of 102 strings with monotone in-range offsets for 0827).

It returns booleans; nothing here prints or keeps payload bytes. It opens no write path: the `hdcp` domain of these ranges and the
partition-id rule still refuse every patch, build and pin.
"""

from __future__ import annotations

FINGERPRINT = {0x0817: {"length": 5424, "entries": 20}, 0x0827: {"length": 1648, "languages": 2, "strings": 102}}
FLAG_COMPRESSED = 4


def gate(ident: int, length: int, flags: int | None) -> bool:
    """True when the table row (id, length, flags) may be read at all."""
    fp = FINGERPRINT.get(ident)
    return fp is not None and length == fp["length"] and flags is not None and bool(flags & FLAG_COMPRESSED)


def _be(d: bytes, at: int, n: int) -> int | None:
    return int.from_bytes(d[at:at + n], "big") if at >= 0 and at + n <= len(d) else None


def verify(ident: int, d: bytes) -> bool:
    """True when the inflated bytes have the released container structure."""
    fp = FINGERPRINT.get(ident)
    if fp is None or d[:4] != b"MST\0":
        return False
    if ident == 0x0817:
        n = _be(d, 0x40, 2)
        return n == fp["entries"] and _be(d, 4, 4) == 0x42 + 5 * n
    hs, nl = _be(d, 4, 4), _be(d, 64, 4)
    if hs is None or nl != fp["languages"]:
        return False
    for lang in range(nl):
        t = _be(d, 68 + 4 * lang, 4)
        n = _be(d, t, 4) if t is not None else None
        if n != fp["strings"]:
            return False
        offs = [_be(d, t + 4 + 4 * i, 4) for i in range(n + 1)]
        if None in offs or any(a > b for a, b in zip(offs, offs[1:])) or hs + offs[-1] > len(d):
            return False
    return True
