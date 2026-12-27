"""What the reading commands open beyond the parsed partitions, for reading only.

* `menu`: partitions 0817 and 0827 where they are the menu pictures and texts of a listed file. Their number is on the closed
  list, so they are opened only when the file is listed by its hash, its record says "released, general", and the partition
  has the size and structure that were checked for the release (`osd_fingerprint`). On every other file they stay closed.
* `loose`: a partition whose length is not in the partition table but in a 16-byte header in front of it (Dell UP3218K, 0881).

Changing, building and flashing do not use this module: for them 0817 and 0827 stay closed on every file, and a loose partition
is carried unchanged.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from mstarfw import protected
from mstarfw.codecs import deflate
from mstarfw.core import containers
from mstarfw.core.checksums import crc16_partition
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256
from mstarfw.image import inputchip, osd_fingerprint

READ_ONLY = "opened for reading only: its number is on the closed list, so mstarfw does not change it"
LOOSE_ONLY = "its length is not in the partition table, so mstarfw does not change it"


def menu_ids(digest: str | None) -> frozenset[int]:
    """0817 and 0827, as far as the record of the file with this hash releases them."""
    hit = protected.find_image(digest) if digest else None
    if hit is None:
        return frozenset()
    return frozenset(int(r.id, 16) for r in hit[1].ranges if r.kind == "partition" and r.id in ("0817", "0827") and r.classification is not None
                     and r.classification.klass == "G5" and r.classification.state == "general")


def menu(ident: int, length: int, flags: int, raw: bytes) -> tuple[bytes, bytes] | None:
    """(stream, contents) of a released partition, or None when it has not the size and structure of the release."""
    if not osd_fingerprint.gate(ident, length, flags):
        return None
    try:
        content, used = deflate.inflate(raw)
    except (MstarfwError, ValueError):
        return None
    return (raw[:used], content) if osd_fingerprint.verify(ident, content) else None


@dataclass(frozen=True)
class Loose:
    ident: int
    address: int  # of the 16-byte header
    length: int  # header included
    flags: int
    raw: bytes  # without the header
    stream: bytes | None
    content: bytes
    certain: bool  # size field, end mark and checksum lie exactly where the length says

    @property
    def note(self) -> str:
        return ("length from its own header; the size, end mark and checksum at its end agree" if self.certain
                else "length from its own header, not certain: no size, end mark and checksum at its end confirm it")


def loose(data: bytes, quirks: tuple[dict, ...], table: list[containers.Entry], app_end: int, closed: frozenset[int]) -> list[Loose]:
    """The partitions of `data` whose length is in their own header. One with a closed number, one that runs out of the file, and
    one that reaches into another partition are left alone."""
    out = []
    for q in quirks:
        if q["kind"] != "header-length" or not q["fits"] or (ident := int(q["id"], 16)) in closed:
            continue
        start, end = q["table_address"], q["end"]
        if start < app_end or any(start < e.address + e.length and e.address < end for e in table):
            continue
        raw, stream, certain = data[q["stream_at"] : end], None, False
        content = raw
        if q["header_flag"] & containers.FLAG_COMPRESSED:
            try:
                content, used = deflate.inflate(raw)
            except (MstarfwError, ValueError):
                continue
            stream, tail = raw[:used], raw[used:]
            certain = (len(tail) >= 8 and struct.unpack_from("<I", tail)[0] == len(content) and tail[4:6] == b"\xbe\xef"
                       and crc16_partition(raw[:-2]) == int.from_bytes(raw[-2:], "big"))
        out.append(Loose(ident, start, end - start, q["header_flag"], raw, stream, content, certain))
    return out


def open_parsed(img: containers.Image, data: bytes, closed: frozenset[int]) -> containers.Image:
    """Add to a parsed image what may be read beyond it. `closed`: the numbers that stay closed (`access.closed_ids`)."""
    for ident in menu_ids(sha256(data)):
        p = img.partitions.get(ident)
        if p is not None and (found := menu(ident, p.entry.length, p.entry.flags, p.raw)) is not None:
            p.opaque_reason, (p.stream, p.content) = None, found
    chip = img.partitions.get(inputchip.IDENT)
    if chip is not None and not chip.opaque_reason and inputchip.is_released(sha256(data)):
        chip.raw = inputchip.blank(chip.raw, sha256(data))  # its closed blocks are zeros here
    for x in loose(data, img.quirks, img.entries, img.end, closed | frozenset(containers.OPAQUE_IDS)):
        if x.ident not in img.partitions:
            img.partitions[x.ident] = containers.Partition(containers.Entry(x.ident, x.address, x.length, x.flags), x.raw, x.stream, x.content)
            img.loose[x.ident] = x.note
    return img
