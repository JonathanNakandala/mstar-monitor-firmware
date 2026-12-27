"""The two plain checksums behind the partitions: the trailer CRC-32 and the CRC-32 of the whole file.

* Trailer CRC-32: over [0, trailer position), big endian, at the trailer position. Dell stores zeros there in the UP3218K update
  files. Such a field is not used, and it stays zero in a file built from one that has it zero.
* CRC-32 of the whole file: over everything but the last four bytes, big endian, in the last four bytes. Only the UP3218K files have one
  (in a file that ends at the trailer CRC-32 that field is the same thing). Nobody has seen who checks it.

Both are the plain CRC-32 of `core.checksums`. Neither is a signature, and nothing here reads or writes one.
"""

from __future__ import annotations

from collections.abc import Iterable

from mstarfw.core.checksums import crc32_boot

SIGNATURE_MIN = 128  # a run of this many hex characters after the partitions looks like a signature
SIGNATURE_SCAN = 4096
WHOLE_FILE = "whole-file-crc32"
_HEX = frozenset(b"0123456789abcdefABCDEF")
_EMPTY = (bytes(4), b"\xff" * 4)


def hex_run(data: bytes) -> int:
    """Length of the longest run of hex characters."""
    best = n = 0
    for b in data:
        n = n + 1 if b in _HEX else 0
        best = max(best, n)
    return best


def unused(data: bytes, at: int) -> bool:
    """True when the trailer CRC-32 field at `at` holds zeros and nothing that looks like a signature follows it."""
    return data[at : at + 4] == bytes(4) and hex_run(data[at + 4 : at + 4 + SIGNATURE_SCAN]) < SIGNATURE_MIN


def whole_file(data: bytes, trailer_at: int, quirks: Iterable[dict]) -> int | None:
    """Where the CRC-32 of the whole file is stored, or None when this file has none.

    It is there when the last four bytes fit the rest. In a file changed without it they no longer fit: then the place is known only
    when a partition with its length in its own header (`tablequirks`) ends exactly there, as in the UP3218K files."""
    at = len(data) - 4
    if at < trailer_at + 4:
        return None
    if data[at:] not in _EMPTY and crc32_boot(data[:at]) == int.from_bytes(data[at:], "big"):
        return at
    return at if any(q["kind"] == "header-length" and q["end"] == at for q in quirks) else None


def finish(body: bytes, rest: bytes, trailer_unused: bool, whole_file_crc: bool) -> bytes:
    """The file from everything before the trailer CRC-32 (`body`) and everything after it (`rest`): both checksums as this file uses them."""
    out = body + (bytes(4) if trailer_unused else crc32_boot(body).to_bytes(4, "big")) + rest
    return out[:-4] + crc32_boot(out[:-4]).to_bytes(4, "big") if whole_file_crc else out


__all__ = ["SIGNATURE_MIN", "WHOLE_FILE", "finish", "hex_run", "unused", "whole_file"]
