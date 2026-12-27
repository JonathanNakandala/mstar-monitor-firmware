"""The Python reference of `containers`: the original code, the oracle and the rollback path.

The firmware image: descriptor, prefix, application stream, partition table, partitions, trailer.

One layout covers the Dell UP2718Q flash image (descriptor 0x10000), the LG 28MQ780 image (descriptor 0x11000)
and, by its documented offsets, the Dough ES07D03 package (descriptor 0x10000):

  [0, prefix)            boot area: 8051 stub, AEON loader, power-management code, the descriptor. OPAQUE.
  descriptor (8+ u32 LE)  prefix, load 0x200000, load end, image end, 0, CRC-32 of [prefix, end), 0, 0,
                          trailer position, descriptor offset
  [prefix, prefix+0x3800) uncompressed AEON head; the partition table is at prefix+0x2000
  [prefix+0x3800, end-6)  application: raw DEFLATE; then u32 LE inflated size and a u16 (end-6 .. end)
  [end, first)            gap kept verbatim
  partitions              packed; compressed ones: stream, u32 LE size, BE EF, zero pad to 8, CRC-16 BE
  trailer position        CRC-32 BE of [0, position); the loader ignores it on Dell [C per notes]
  rest                    kept verbatim (but for a CRC-32 of the whole file in its last four bytes: `core.trailer`)

Partitions that must never leave the image as files (Secure R2 firmware, HDCP key material) are OPAQUE.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

import structlog

from mstarfw.core import tablequirks, trailer
from mstarfw.core.checksums import crc16_partition, crc32_boot
from mstarfw.codecs import deflate
from mstarfw.core.errors import ChecksumError, FormatError, RefusedError
from mstarfw.core.io import Reader, sha256

log = structlog.get_logger()

TABLE_MAGIC = bytes.fromhex("54454c0958336900")
PREFIX_LENGTH = 0x3800
TABLE_OFFSET_IN_PREFIX = 0x2000
LOAD_ADDRESS = 0x200000
# every load address the descriptor finder knows, in the order tried (mirrors `mstar_image::LOAD_ADDRESSES`)
LOAD_ADDRESSES = (LOAD_ADDRESS, 0x180000)
# Partitions that are never written to a file and never replaced.
OPAQUE_IDS = {
    0x0107: "Secure R2 slot of the MST9U3 projector image (off limits) [I]",
    0x0109: "Secure R2 CPU firmware (off limits)",
    0x0817: "HDCP key material [I, ES07D03 doc]",
    0x0827: "HDCP key material [I, ES07D03 doc]",
    0xD000: "end marker, 8 raw bytes",
}
FLAG_COMPRESSED = 4


@dataclass
class Entry:
    ident: int
    address: int
    length: int
    flags: int


@dataclass
class Partition:
    entry: Entry
    raw: bytes  # the stored bytes, exactly as in the image
    stream: bytes | None = None  # DEFLATE stream (compressed partitions)
    content: bytes | None = None  # inflated content
    tail: bytes | None = None  # size, marker, pad, crc16
    opaque_reason: str | None = None

    @property
    def compressed(self) -> bool:
        return bool(self.entry.flags & FLAG_COMPRESSED)


@dataclass
class Image:
    data: bytes
    descriptor_at: int
    prefix: int
    table_at: int
    desc: tuple[int, ...]
    entries: list[Entry]
    app_stream: bytes
    app_content: bytes
    app_tail: bytes  # 6 bytes at end-6
    gap: bytes  # [end, first partition)
    partitions: dict[int, Partition]
    trailer_at: int
    rest: bytes  # after the trailer CRC
    checks: dict[str, bool] = field(default_factory=dict)
    rows: tuple[int, ...] = ()  # table row index of each entry (differs from the position when tolerated quirk rows sit between)
    quirks: tuple[dict, ...] = ()  # tolerated table rows (`tablequirks`): placeholders and header-carried lengths
    app_pad: int = 0  # zero bytes between the application stream and its 6-byte tail (a shorter stream kept in its stock slot)
    trailer_unused: bool = False  # the trailer CRC-32 field holds zeros and stays that way (`core.trailer`)
    whole_file_crc: bool = False  # the last four bytes are a CRC-32 of the whole file
    loose: dict[int, str] = field(default_factory=dict)  # partitions that `image.opened` added for reading: id -> where the length comes from

    @property
    def end(self) -> int:
        return self.desc[3]

    @property
    def app_start(self) -> int:
        return self.prefix + PREFIX_LENGTH

    def region_list(self) -> list[dict]:
        """Opaque regions, by offset and length only."""
        regions = [{"name": "boot-and-pm", "offset": 0, "length": self.prefix, "reason": "8051 stub, loader, PM code, descriptor"}]
        for p in self.partitions.values():
            if p.opaque_reason:
                regions.append({"name": f"partition-{p.entry.ident:04x}", "offset": p.entry.address, "length": p.entry.length,
                                "reason": p.opaque_reason})
        return regions


def find_table(data: bytes) -> int:
    i = data.find(TABLE_MAGIC)
    if i < 0:
        raise FormatError("partition table magic 54 45 4c 09 58 33 69 00 not found")
    return i


def find_descriptor(data: bytes, prefix: int) -> int:
    for load in LOAD_ADDRESSES:  # the default first: an image that has its pair is found exactly as before
        pattern = struct.pack("<II", prefix, load)
        at = 0
        while (at := data.find(pattern, at, prefix)) >= 0:
            if at % 4 == 0:
                return at
            at += 1
    raise FormatError("image descriptor not found")


def parse_partition_blob(entry: Entry, raw: bytes, check_crc: bool = True) -> Partition:
    p = Partition(entry, raw)
    if entry.ident in OPAQUE_IDS:
        p.opaque_reason = OPAQUE_IDS[entry.ident]
        return p
    if not p.compressed:
        return p
    content, used = deflate.inflate(raw)
    tail = raw[used:]
    if len(tail) < 8 or struct.unpack_from("<I", tail)[0] != len(content) or tail[4:6] != b"\xbe\xef":
        raise FormatError(f"partition {entry.ident:04x}: unexpected tail {tail[:8].hex()}")
    if check_crc and crc16_partition(raw[:-2]) != int.from_bytes(raw[-2:], "big"):
        raise ChecksumError(f"partition {entry.ident:04x}: CRC-16 mismatch")
    p.stream, p.content, p.tail = raw[:used], content, tail
    return p


def _locate_py(data: bytes) -> tuple[int, int, int, tuple[int, ...], list[Entry]]:
    """Table, prefix, descriptor, its twelve words and the table entries, with the checks and their order."""
    table_at = find_table(data)
    prefix = table_at - TABLE_OFFSET_IN_PREFIX
    if prefix < 0:
        raise FormatError("partition table too close to the start")
    descriptor_at = find_descriptor(data, prefix)
    r = Reader(data)
    desc = r.unpack("<12I", descriptor_at)
    end = desc[3]
    if not prefix + PREFIX_LENGTH < end <= len(data):
        raise FormatError("descriptor end is out of range")
    count = r.u16be(table_at + 12)
    entries = [Entry(*r.unpack(">HIIB", table_at + 14 + 11 * i)) for i in range(count)]
    if not entries:
        raise FormatError("empty partition table")
    return table_at, prefix, descriptor_at, desc, entries


def parse_image(data: bytes, locate=_locate_py) -> Image:
    """`locate` finds the structures (the facade in `containers` passes the shared native one); the rest is here."""
    table_at, prefix, descriptor_at, desc, all_rows = locate(data)
    normal, quirks = tablequirks.split(data, all_rows)
    entries = [e for _, e in normal]
    if not entries:
        raise FormatError("empty partition table")
    r = Reader(data)
    end = desc[3]
    stream_end = end - 6
    app_stream_region = data[prefix + PREFIX_LENGTH : stream_end]
    content, used = deflate.inflate(app_stream_region)
    app_stream = app_stream_region[:used]
    app_pad = len(app_stream_region) - used
    if app_pad and any(app_stream_region[used:]):  # zero fill between the stream and the tail is a kept slot (full-dump edit); anything else is not
        raise FormatError("application stream does not fill its region")
    app_tail = data[stream_end:end]
    if struct.unpack_from("<I", app_tail)[0] != len(content):
        raise FormatError("application size field does not match the inflated length")
    first = min(e.address for e in entries)
    parts: dict[int, Partition] = {}
    for e in sorted(entries, key=lambda e: e.address):
        parts[e.ident] = parse_partition_blob(e, r.slice(e.address, e.length))
    last = max(entries, key=lambda e: e.address)
    for a, b in zip(sorted(entries, key=lambda e: e.address), sorted(entries, key=lambda e: e.address)[1:]):
        if a.address + a.length != b.address:
            raise FormatError("partitions are not packed")
    trailer_at = last.address + last.length
    img = Image(data, descriptor_at, prefix, table_at, desc, entries, app_stream, content, app_tail,
                data[end:first], parts, trailer_at, data[trailer_at + 4 :], rows=tuple(i for i, _ in normal), quirks=tuple(quirks), app_pad=app_pad,
                trailer_unused=trailer.unused(data, trailer_at))
    whole_at = trailer.whole_file(data, trailer_at, quirks)
    img.whole_file_crc = whole_at is not None
    img.checks = {"descriptor_crc32": crc32_boot(data[prefix:end]) == desc[5]}
    if not img.trailer_unused:
        img.checks["trailer_crc32"] = crc32_boot(data[:trailer_at]) == r.u32be(trailer_at)
    img.checks["descriptor_trailer_position"] = desc[8] == trailer_at
    if whole_at is not None:
        img.checks["whole_file_crc32"] = crc32_boot(data[:whole_at]) == r.u32be(whole_at)
    return img


def build_partition_blob(content_stream: bytes, size: int, total: int | None = None) -> bytes:
    """stream + u32 size + BE EF + zero pad + CRC-16. `total` pads to that length (else to a multiple of 8)."""
    body = content_stream + struct.pack("<I", size) + b"\xbe\xef"
    want = total if total is not None else (len(body) + 2 + 7) // 8 * 8
    if want < len(body) + 2:
        raise RefusedError(f"stream needs {len(body) + 2} bytes but the slot has {want}")
    body += b"\0" * (want - 2 - len(body))
    return body + crc16_partition(body).to_bytes(2, "big")


def assemble(img: Image, blobs: dict[int, bytes], app_stream: bytes | None = None) -> bytes:
    """The image with partition bytes `blobs` (id -> stored bytes, default the original) and, optionally, a
    new application stream. Table entries, descriptor and CRCs are fixed. Never changes the boot area."""
    data = img.data
    stream = img.app_stream if app_stream is None else app_stream
    app_content_size = struct.unpack_from("<I", img.app_tail)[0]
    new_end = img.app_start + len(stream) + 6
    head = bytearray(data[: img.app_start])
    head_gap = img.gap
    ordered = sorted(img.entries, key=lambda e: e.address)
    pos = new_end + len(head_gap)
    new_entries = {}
    body = bytearray()
    for e in ordered:
        blob = blobs.get(e.ident, img.partitions[e.ident].raw)
        new_entries[e.ident] = Entry(e.ident, pos + len(body), len(blob), e.flags)
        body += blob
    trailer_at = pos + len(body)
    # table entries, in place inside the prefix
    if any(q["kind"] == "header-length" for q in img.quirks) and any(len(b) != img.partitions[i].entry.length for i, b in blobs.items()):
        raise RefusedError("the image has a header-carried partition after the trailer; changing a partition length would move it")
    for i, e in enumerate(img.entries):
        ne = new_entries[e.ident]
        struct.pack_into(">HIIB", head, img.table_at + 14 + 11 * (img.rows[i] if img.rows else i), ne.ident, ne.address, ne.length, ne.flags)
    # image length fields
    load_end = struct.unpack_from("<I", head, img.descriptor_at + 8)[0]
    old_end = img.end
    struct.pack_into("<I", head, img.descriptor_at + 8, load_end + (new_end - old_end))
    struct.pack_into("<I", head, img.descriptor_at + 12, new_end)
    struct.pack_into("<I", head, img.descriptor_at + 32, trailer_at)
    struct.pack_into("<I", head, img.prefix + 0x114A, new_end - img.prefix)
    app_tail = struct.pack("<I", app_content_size) + img.app_tail[4:]
    out = bytearray(head) + stream + app_tail + head_gap + body
    struct.pack_into("<I", out, img.descriptor_at + 20, crc32_boot(bytes(out[img.prefix : new_end])))
    return trailer.finish(bytes(out), img.rest, img.trailer_unused, img.whole_file_crc)


def describe(img: Image) -> dict:
    d = _describe(img)
    if getattr(img, "quirks", ()):  # only when present: the output of an ordinary image is unchanged
        d["table_quirks"] = list(img.quirks)
    return d


def _describe(img: Image) -> dict:
    return {
        "length": len(img.data),
        "sha256": sha256(img.data),
        "descriptor_at": img.descriptor_at,
        "prefix": img.prefix,
        "table_at": img.table_at,
        "end": img.end,
        "app_stream": {"offset": img.app_start, "length": len(img.app_stream), "inflated": len(img.app_content)},
        "checks": img.checks,
        "partitions": [
            {"id": f"{p.entry.ident:04x}", "address": p.entry.address, "length": p.entry.length, "flags": p.entry.flags,
             "compressed": p.compressed, "opaque": p.opaque_reason, "inflated": None if p.content is None else len(p.content)}
            for p in img.partitions.values()
        ],
    }
