"""Recompute the checksum fields of an image: partition CRC-16s, the trailer CRC-32 and the CRC-32 of the whole file.

Fields, in the order they are checked:
  * `partition-crc16` for every compressed, non-opaque partition: CRC-16 (0x8005, seed 0) over the stored blob without
    its last two bytes, stored big endian in those two bytes [C]. Raw partitions are not all CRC-terminated [U], so they
    are never touched; opaque partitions (0109, 0817, 0827, d000) are carried byte-identical and never recomputed.
  * `boot-crc32`: the descriptor CRC-32 over [descriptor start, application end) (stock Dell 0xEFE7399D over
    [0x30080, 0x15e474)). It is only VERIFIED. If it is stale, fixing is refused: rewriting it would hide a change inside
    the range the loader checks, and `mstarfw.image.edit`/the writer already recompute it for deliberate edits [C].
  * `trailer-crc32`: CRC-32 over [0, trailer position), big endian, four bytes at the trailer position [C]. It is
    recomputed after the partition fixes, which change the bytes it covers. A field that holds zeros is not used and stays zero.
  * `whole-file-crc32`: CRC-32 over everything but the last four bytes, stored in them, big endian; only in files that have
    one (Dell UP3218K, see `core.trailer`). Recomputed last. Who checks it is unknown [U].
The signature-looking string after the trailer CRC is never read, recomputed or changed. The 16-bit byte sum the Dell
updater compares is reported before and after (information, not a stored field).
Nothing here decodes or prints partition bytes: results carry offsets, lengths and checksum values only.
"""

from __future__ import annotations

from dataclasses import dataclass

from mstarfw.core import containers, trailer
from mstarfw.core.checksums import crc16_partition, crc32_boot
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.image import layout as layout_mod
from mstarfw.image.lint import sum16


@dataclass(frozen=True)
class Field:
    name: str  # "partition-crc16", "boot-crc32", "trailer-crc32", "whole-file-crc32"
    label: str  # "partition 0820", "descriptor", "trailer"
    offset: int  # file offset of the stored value
    width: int  # bytes
    stored: int
    computed: int
    fixable: bool
    big: bool = True  # byte order of the stored value
    used: bool = True  # False: the field holds zeros in this kind of file and stays zero

    @property
    def ok(self) -> bool:
        return not self.used or self.stored == self.computed

    @property
    def state(self) -> str:
        return "not used" if not self.used else "ok" if self.ok else "stale"

    def as_dict(self) -> dict:
        return {"field": self.name, "label": self.label, "offset": self.offset, "width": self.width,
                "stored": f"{self.stored:0{2 * self.width}x}", "computed": f"{self.computed:0{2 * self.width}x}", "ok": self.ok, **({} if self.used else {"used": False})}


@dataclass(frozen=True)
class Change:
    field: str
    label: str
    offset: int
    width: int
    old: int
    new: int

    def as_dict(self) -> dict:
        return {"field": self.field, "label": self.label, "offset": self.offset,
                "old": f"{self.old:0{2 * self.width}x}", "new": f"{self.new:0{2 * self.width}x}"}


@dataclass(frozen=True)
class FixResult:
    data: bytes
    changes: tuple[Change, ...]
    sum16_old: int
    sum16_new: int


def inspect(data: bytes) -> list[Field]:
    """Every checksum field of `data` with its stored and computed value. Raises FormatError if the layout is unusable."""
    lay = layout_mod.scan(data)
    if lay.desc is None or lay.trailer_at is None or not lay.entries or lay.prefix is None:
        raise FormatError("not a usable MStar image: " + "; ".join(n[2] for n in lay.notes if n[0] == layout_mod.FAIL))
    out: list[Field] = []
    for e in sorted(lay.entries, key=lambda x: x.address):
        if not e.flags & containers.FLAG_COMPRESSED or e.ident in containers.OPAQUE_IDS:
            continue
        if e.length < 3 or e.address + e.length > len(data):
            raise FormatError(f"partition {e.ident:04x} is out of the image")
        at = e.address + e.length - 2
        out.append(Field("partition-crc16", f"partition {e.ident:04x}", at, 2, int.from_bytes(data[at:at + 2], "big"),
                         crc16_partition(data[e.address:at]), True))
    start, end = lay.desc[0], lay.desc[3]
    if not 0 <= start < end <= len(data):
        raise FormatError(f"descriptor range [{start:#x}, {end:#x}) is outside the image")
    out.append(Field("boot-crc32", "descriptor", lay.descriptor_at + 20, 4, lay.desc[5], crc32_boot(data[start:end]), False, False))
    t = lay.trailer_at
    if t + 4 > len(data):
        raise FormatError("no room for the trailer CRC-32")
    out.append(Field("trailer-crc32", "trailer", t, 4, int.from_bytes(data[t:t + 4], "big"), crc32_boot(data[:t]), True,
                     used=not trailer.unused(data, t)))
    at = trailer.whole_file(data, t, lay.quirks)
    if at is not None:
        out.append(Field(trailer.WHOLE_FILE, "whole file", at, 4, int.from_bytes(data[at:], "big"), crc32_boot(data[:at]), True))
    return out


def stale(data: bytes) -> list[Field]:
    return [f for f in inspect(data) if not f.ok]


def fix(data: bytes) -> FixResult:
    """Recompute the fixable fields. Refuses (RefusedError) if the boot-range CRC-32 is stale."""
    before = inspect(data)
    boot = next(f for f in before if f.name == "boot-crc32")
    if not boot.ok:
        raise RefusedError(
            f"the boot-range CRC-32 at {boot.offset:#x} is stale (stored {boot.stored:#010x}, computed {boot.computed:#010x}): "
            "the bytes the loader checks changed, and fixcrc does not rewrite that value. Rebuild through mstarfw.image.edit "
            "(which recomputes it for a deliberate edit) or restore the original bytes")
    buf = bytearray(data)
    for f in before:
        if f.name == "partition-crc16" and not f.ok:
            buf[f.offset:f.offset + 2] = f.computed.to_bytes(2, "big")
    after_parts = inspect(bytes(buf))  # the trailer CRC covers the partition bytes just fixed
    tr = next(f for f in after_parts if f.name == "trailer-crc32")
    if not tr.ok:
        buf[tr.offset:tr.offset + 4] = tr.computed.to_bytes(4, "big")
    if any(f.name == trailer.WHOLE_FILE for f in before):  # over everything fixed above
        buf[-4:] = crc32_boot(bytes(buf[:-4])).to_bytes(4, "big")
    out = bytes(buf)
    def now(a: Field) -> int:
        return int.from_bytes(out[a.offset:a.offset + a.width], "big" if a.big else "little")

    changes = tuple(Change(a.name, a.label, a.offset, a.width, a.stored, now(a)) for a in before if now(a) != a.stored)
    final = inspect(out)
    assert all(f.ok for f in final if f.fixable), "fixcrc left a fixable field stale"
    return FixResult(out, changes, sum16(data), sum16(out))
