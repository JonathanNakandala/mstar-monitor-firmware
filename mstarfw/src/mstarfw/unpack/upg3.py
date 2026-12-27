"""UPG3 container: the outer structure only.

Header (12 bytes): magic `UPG3`, u32 LE format version, u32 LE manifest length; then the manifest; then the payload.
The manifest is encrypted or obfuscated and is NEVER read, hashed, measured or decoded here.
No key blob is used. The payload is split by the
structure found on the Dell UP3218K package [I]: it is a whole number of equal copies, each a flash-image prefix whose
partition-table magic sits at the same relative offset. Without the manifest the per-copy role (alternate or per-chip
image) stays unknown [U].
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from mstarfw.core.containers import TABLE_MAGIC, TABLE_OFFSET_IN_PREFIX
from mstarfw.unpack.limits import UnpackError, sha256_hex

MAGIC = b"UPG3"
HEADER = 12
MAX_COPIES = 8
MAX_MANIFEST = 1 << 20


@dataclass(frozen=True)
class Upg3:
    version: int
    manifest_length: int
    payload_at: int
    payload_length: int
    copies: tuple[tuple[int, int], ...]  # (offset in the file, length) of each payload copy
    rule: str


def sniff(data: bytes) -> bool:
    return data[:4] == MAGIC


def _table_at(blob: bytes) -> int | None:
    i = blob.find(TABLE_MAGIC, 0, 1 << 20)
    return i if i >= TABLE_OFFSET_IN_PREFIX else None


def parse(data: bytes) -> Upg3:
    if not sniff(data) or len(data) < HEADER:
        raise UnpackError("not a UPG3 container")
    version, mlen = struct.unpack_from("<II", data, 4)
    at = HEADER + mlen
    if mlen > MAX_MANIFEST or at >= len(data):
        raise UnpackError(f"manifest length {mlen} does not fit the file")
    payload = data[at:]
    for n in range(2, MAX_COPIES + 1):
        if len(payload) % n == 0:
            size = len(payload) // n
            parts = [payload[i * size:(i + 1) * size] for i in range(n)]
            if (t := _table_at(parts[0])) is not None and all(_table_at(p) == t for p in parts):
                offsets = tuple((at + i * size, size) for i in range(n))
                return Upg3(version, mlen, at, len(payload), offsets, f"{n} equal payload copies, each with the partition-table magic at the same offset [I]")
    if _table_at(payload) is not None:
        return Upg3(version, mlen, at, len(payload), ((at, len(payload)),), "one payload copy with a partition-table magic [I]")
    return Upg3(version, mlen, at, len(payload), (), "payload structure not recognised [U]")


def layout(data: bytes) -> dict:
    """Clear-text layout facts derived from the 12-byte header, the file length and the copy split (UPG3a).

    Only lengths and offsets: no manifest byte is read. `copy_size_equal_split` is the [I] equal-split rule, not a field the
    file carries; `tail_bytes` is whatever follows the last copy (0 on the UP3218K package).
    """
    u = parse(data)
    end = u.copies[-1][0] + u.copies[-1][1] if u.copies else len(data)
    return {"header_length": HEADER, "manifest_at": HEADER, "manifest_end": HEADER + u.manifest_length,
            "manifest_length_mod_16": u.manifest_length % 16, "payload_at_equals_manifest_end": u.payload_at == HEADER + u.manifest_length,
            "file_length": len(data), "copy_count": len(u.copies), "copy_size_equal_split": u.copies[0][1] if u.copies else None,
            "copy_offsets": [o for o, _ in u.copies], "tail_bytes": len(data) - end}


def describe(data: bytes) -> dict:
    u = parse(data)
    return {"layout": layout(data), "magic": "UPG3", "format_version": u.version, "manifest_length": u.manifest_length, "manifest": "not read (encrypted; not decoded by this project)",
            "payload_at": u.payload_at, "payload_length": u.payload_length, "split_rule": u.rule, "copies": [{"offset": o, "length": n} for o, n in u.copies]}


def copies(data: bytes) -> list[tuple[str, bytes]]:
    """The payload copies as (name, bytes): names are `copy-A`, `copy-B`, ... in file order."""
    u = parse(data)
    return [(f"copy-{chr(65 + i)}", data[o:o + n]) for i, (o, n) in enumerate(u.copies)]


def copy_sha256(data: bytes) -> list[str]:
    return [sha256_hex(b) for _, b in copies(data)]
