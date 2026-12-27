"""Regions of an image: every byte belongs to exactly one region of one kind.

Kinds: `computed` (a pure function of other regions: d000, the trailer CRC-32, the CRC-32 of the whole file), `payload` (author controlled: the
prefix/table/application area, the compressed and raw partitions), `sealed` (opaque, carried by hash: the boot area,
Secure R2 0109, key partitions 0817/0827, the trailer text and signature) and `fill` (0xFF or 0x00 runs).

A `Plan` is the layout facts the field model needs: where the descriptor, table and application are and how the
partitions are PLACED (packed one after the other behind the application plus its kept gap). It is read from an image
here; a later build step constructs it from payload sizes instead. Nothing here reads sealed content: a region
carries offset, length and a 16-hex sha256 prefix, never bytes.
"""

from __future__ import annotations

import hashlib
import itertools
from dataclasses import dataclass

from mstarfw.codecs import deflate
from mstarfw.core import containers, trailer
from mstarfw.core.errors import FormatError
from mstarfw.image import layout as layout_mod

COMPUTED, PAYLOAD, SEALED, FILL = "computed", "payload", "sealed", "fill"
KINDS = (COMPUTED, PAYLOAD, SEALED, FILL)
D000 = 0xD000


@dataclass(frozen=True)
class PlanEntry:
    index: int  # row in the partition table, rows that hold no partition counted
    ident: int
    flags: int
    address: int  # where the plan places it (packed, in address order)
    length: int  # its blob length (the plan's input, never recomputed)
    stored_address: int  # what the table holds

    @property
    def compressed(self) -> bool:
        return bool(self.flags & containers.FLAG_COMPRESSED)

    @property
    def sealed(self) -> bool:
        return self.ident in containers.OPAQUE_IDS and self.ident != D000

    @property
    def end(self) -> int:
        return self.address + self.length


@dataclass(frozen=True)
class Plan:
    size: int
    prefix: int
    descriptor_at: int
    table_at: int
    load_base: int  # descriptor +4, the load address, carried
    app_start: int
    app_end: int  # app_start + deflate stream + 6 tail bytes
    app_inflated: int
    gap: int  # kept verbatim between the application and the first partition
    entries: tuple[PlanEntry, ...]  # in placement (address) order

    @property
    def trailer_at(self) -> int:
        return self.entries[-1].end

    def symbols(self) -> dict[str, int]:
        return {"size": self.size, "prefix": self.prefix, "descriptor_at": self.descriptor_at, "table_at": self.table_at,
                "load_base": self.load_base, "app_start": self.app_start, "app_end": self.app_end,
                "app_inflated": self.app_inflated, "trailer_at": self.trailer_at}


@dataclass(frozen=True)
class Region:
    id: str
    kind: str
    start: int
    end: int
    label: str
    sha: str | None  # 16 hex of sha256 of the bytes (None for fills); the bytes themselves are never kept

    @property
    def length(self) -> int:
        return self.end - self.start

    def as_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "start": self.start, "end": self.end, "length": self.length,
                "label": self.label, "sha256_16": self.sha}


def plan_of(data: bytes) -> Plan:
    """The Plan of an existing image (raises FormatError when the structure is unusable)."""
    lay = layout_mod.scan(data)
    if lay.desc is None or not lay.entries or lay.prefix is None or lay.descriptor_at is None or lay.table_at is None:
        raise FormatError("not a usable MStar image: " + "; ".join(n[2] for n in lay.notes if n[0] == layout_mod.FAIL))
    # A table row that is not a partition (an unused one, one with its length elsewhere) is no entry, but it keeps its place in the table.
    skipped = {q["row"] for q in lay.quirks}
    rows = [r for r in range(len(lay.entries) + len(skipped)) if r not in skipped]
    app_start = lay.prefix + containers.PREFIX_LENGTH
    stored_end = lay.desc[3]
    if not app_start < stored_end <= len(data):
        raise FormatError(f"descriptor end {stored_end:#x} is outside the image")
    content, used = deflate.inflate(data[app_start:stored_end])
    app_end = app_start + used + 6
    ordered = sorted(zip(rows, lay.entries), key=lambda ie: ie[1].address)
    gap = ordered[0][1].address - stored_end  # measured between STORED values: kept verbatim, never recomputed
    pos, entries = app_end + gap, []
    for i, e in ordered:
        entries.append(PlanEntry(i, e.ident, e.flags, pos, e.length, e.address))
        pos += e.length
    return Plan(len(data), lay.prefix, lay.descriptor_at, lay.table_at, lay.desc[1], app_start, app_end, len(content), gap, tuple(entries))


def _sha(data: bytes, start: int, end: int) -> str:
    return hashlib.sha256(data[start:end]).hexdigest()[:16]


def _trailer_text_end(rest: bytes, base: int) -> int:
    """End offset of the sealed text/signature that follows the trailer CRC: before the trailing 0x00 then 0xFF fills."""
    n = len(rest.rstrip(b"\x00"))
    return base + len(rest[:n].rstrip(b"\xff"))


def regions_of(data: bytes, plan: Plan | None = None) -> list[Region]:
    """The region list of an image, tiling [0, len(data)). Hashes only; sealed bytes are never kept or printed."""
    p = plan or plan_of(data)
    out: list[Region] = []

    def add(rid: str, kind: str, a: int, b: int, label: str) -> None:
        if b > a:
            out.append(Region(rid, kind, a, b, label, None if kind == FILL else _sha(data, a, b)))

    add("boot", SEALED, 0, p.prefix, "boot area: 8051 stub, loader, PM banks, descriptor (descriptor words are computed overlay fields)")
    add("prefix-app", PAYLOAD, p.prefix, p.entries[0].address, "prefix, partition table, application stream, kept gap")
    for e in p.entries:
        kind = SEALED if e.sealed else COMPUTED if e.ident == D000 else PAYLOAD
        add(f"partition-{e.ident:04x}", kind, e.address, e.end, f"partition {e.ident:04x}")
    t = p.trailer_at
    if trailer.unused(data, t):
        add(f"fill-{t:x}", FILL, t, t + 4, "trailer CRC-32 field, not used")
    else:
        add("trailer-crc32", COMPUTED, t, t + 4, "trailer CRC-32 over [0, trailer position)")
    whole = trailer.whole_file(data, t, layout_mod.scan(data).quirks)
    if whole is not None:
        add("after-trailer", SEALED, t + 4, whole, "everything behind the trailer (carried unchanged)")
        add(trailer.WHOLE_FILE, COMPUTED, whole, whole + 4, "CRC-32 of the whole file")
        return out
    text_end = _trailer_text_end(data[t + 4:], t + 4)
    add("trailer-text", SEALED, t + 4, text_end, "trailer text and signature (carried unchanged)")
    pos = text_end
    for byte, grp in itertools.groupby(data[text_end:]):
        n = len(list(grp))
        add(f"fill-{pos:x}", FILL, pos, pos + n, f"fill {byte:#04x}")
        pos += n
    return out


def tiling_problems(regions: list[Region], size: int) -> list[str]:
    """Gaps, overlaps and out-of-range ends of a region list against a flash/file size (empty when it tiles)."""
    problems, pos = [], 0
    for r in sorted(regions, key=lambda r: (r.start, r.end)):
        if r.start > pos:
            problems.append(f"gap [{pos:#x}, {r.start:#x}) before {r.id}")
        elif r.start < pos:
            problems.append(f"overlap [{r.start:#x}, {min(pos, r.end):#x}) at {r.id}")
        pos = max(pos, r.end)
    if pos != size:
        problems.append(f"regions end at {pos:#x}, size is {size:#x}")
    return problems


def region_at(regions: list[Region], offset: int) -> Region | None:
    return next((r for r in regions if r.start <= offset < r.end), None)
