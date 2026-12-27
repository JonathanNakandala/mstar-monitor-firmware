"""Serialise a `FirmwareImage` back to bytes with every size and checksum recomputed.

For an untouched image the output is byte-identical to the input. After edits it: rebuilds edited partition blobs
(DEFLATE stream, u32 size, BE EF, zero pad, CRC-16), repacks the partitions back to back, rewrites the partition
table entries, the descriptor end/load-end/trailer-position words and the descriptor CRC-32 over [prefix, end),
and appends the trailer CRC-32 over everything before it (or the zeros of a file that does not use the field; a CRC-32 of the whole
file in the last four bytes is computed last, see `core.trailer`). An application with `pad > 0` (a shorter stream kept in
its stock slot, see `edit.replace_application`) is written as stream, `pad` zero bytes, 6-byte tail: the tail, the
descriptor end words, the length word at prefix+0x114a, the table and every later partition then stay at their stock
offsets and the file keeps its length; only the boot CRC word and the trailer CRC-32 change. It never changes the boot area outside those fields and
never recomputes anything signature-like (`rest` is carried through).

The 16-bit byte sum the Dell updater compares is `sum16(data)` (see `lint.sum16`); it is information, not a field.
"""

from __future__ import annotations

import struct
from pathlib import Path

from mstarfw.core import trailer
from mstarfw.core.checksums import crc32_boot
from mstarfw.core.errors import RefusedError
from mstarfw.image.model import FirmwareImage


def place(img: FirmwareImage) -> tuple[bytes, dict[int, tuple[int, int]], int, int]:
    """Blobs and positions: (concatenated partition bytes, ident -> (address, length), new application end, trailer position)."""
    new_end = img.app_start + len(img.app.stream) + img.app.pad + 6
    pos = new_end + len(img.gap)
    body = bytearray()
    where: dict[int, tuple[int, int]] = {}
    for p in img.parts:
        blob = p.blob()
        where[p.ident] = (pos + len(body), len(blob))
        body += blob
    return bytes(body), where, new_end, pos + len(body)


def write(img: FirmwareImage) -> bytes:
    body, where, new_end, trailer_at = place(img)
    head = bytearray(img.head)
    d = img.descriptor_at
    flags = {p.ident: p.flags for p in img.parts}
    if any(q["kind"] == "header-length" for q in img.quirks) and trailer_at != struct.unpack_from("<I", img.head, d + 32)[0]:
        raise RefusedError("the image has a header-carried partition after the trailer; changing partition lengths would move it")
    for i, ident in enumerate(img.table):
        address, length = where[ident]
        struct.pack_into(">HIIB", head, img.table_at + 14 + 11 * (img.rows[i] if img.rows else i), ident, address, length, flags[ident])
    old_end = struct.unpack_from("<I", head, d + 12)[0]
    load_end = struct.unpack_from("<I", head, d + 8)[0]
    struct.pack_into("<I", head, d + 8, load_end + (new_end - old_end))
    struct.pack_into("<I", head, d + 12, new_end)
    struct.pack_into("<I", head, d + 32, trailer_at)
    struct.pack_into("<I", head, img.prefix + 0x114A, new_end - img.prefix)
    app_tail = struct.pack("<I", len(img.app.content)) + img.app.tail[4:]
    out = bytearray(head) + img.app.stream + bytes(img.app.pad) + app_tail + img.gap + body
    struct.pack_into("<I", out, d + 20, crc32_boot(bytes(out[img.prefix : new_end])))
    return trailer.finish(bytes(out), img.rest, img.trailer_unused, img.whole_file_crc)


def write_new(img: FirmwareImage, path: str | Path) -> int:
    """Write the image to a NEW file (never overwrites; refuses an existing path). Returns the byte count."""
    p = Path(path)
    if p.exists():
        raise RefusedError(f"{p} exists; never overwritten")
    data = write(img)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return len(data)
