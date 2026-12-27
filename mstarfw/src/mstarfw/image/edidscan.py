"""Where `mstarfw edid` looks for EDID blocks in an image, and what it refuses to read.

The inflated application is scanned, and partition 010F where it is released: on the listed KTC M27P20P, GP27U and Dough
Spectrum One images it is the firmware of an input front-end chip and holds the products' EDIDs (see
`image/inputchip.py`); its closed blocks are zeroed before the scan. Every other partition is skipped by name, and the boot
and standby area is scanned only where its key areas are recorded, without them (`image/bootareas.py`). Closed partitions are
never read, hashed or printed; their grade and what they are come from `image/leftout.py`. On an image that is not listed 010F
is not read. 0110-0122 are not understood and stay unread.

The plan is built from the partition table alone (prefix = table - 0x2000, application = the DEFLATE stream at prefix + 0x3800), so it also works when
the image descriptor cannot be parsed (the S718QL has load address 0x180000) and no partition is opened. A file with no partition table at all
(a PD or hub image, a Realtek image) is scanned as a whole file, because nothing in it is a known protected region.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mstarfw import protected
from mstarfw.codecs import deflate
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256
from mstarfw.formats import edid
from mstarfw.image import access, inputchip, layout, leftout, opened



@dataclass
class Region:
    name: str
    data: bytes
    file_offset: int | None = None  # where the bytes sit in the image file; None for the inflated application


@dataclass
class Plan:
    mode: str  # partition-table | raw-file
    regions: list[Region] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)

    def skipped_text(self) -> str:
        return "; ".join(f"{s['name']} ({s['reason']})" for s in self.skipped)


def _skip(ident: int, address: int, length: int, closed: dict[int, leftout.Area]) -> dict:
    reason = f"{closed[ident].sentence()}: never read" if ident in closed else "not a known EDID location, not scanned"
    if ident == inputchip.IDENT:
        reason = f"{inputchip.PROBABLY} (not a listed image): not read"
    return {"name": f"partition {ident:04x}", "offset": address, "length": length, "reason": reason}


def plan(data: bytes) -> Plan:
    """The regions to scan and the list of what is skipped, for any input.

    Built from the partition table alone (never `parse_image`, which would open every partition): the application is the DEFLATE
    stream at prefix + 0x3800 and is the same bytes `parse_image` returns on every image of the library (checked, 41 images)."""
    try:
        table = containers.find_table(data)
        entries = containers.partition_entries(data, table)
    except MstarfwError:
        return Plan("raw-file", [Region("whole file", data, 0)])
    prefix = table - containers.TABLE_OFFSET_IN_PREFIX
    p = Plan("partition-table")
    digest = sha256(data)
    boot = leftout.boot(data, prefix, digest)
    if boot[0].start == 0 and boot[0].end >= prefix:
        p.skipped.append({"name": "boot-and-pm", "offset": 0, "length": prefix, "reason": f"{boot[0].sentence()}: never read"})
    else:
        p.regions.append(Region("boot", access.masked(data[:prefix], [(a.start, min(a.end, prefix), a.what) for a in boot if a.start < prefix]), 0))
        p.skipped += [{"name": f"boot {a.start:#x}+{a.size:#x}", "offset": a.start, "length": a.size, "reason": f"{a.sentence()}: never read"} for a in boot]
    try:
        content, _ = deflate.inflate(data[prefix + containers.PREFIX_LENGTH :])
        areas = leftout.application(data, len(content), digest)
        p.regions.append(Region("application", leftout.blank(content, areas)))
        p.skipped += [{"name": f"application {a.start:#x}+{a.size:#x}", "offset": a.start, "length": a.size, "reason": f"{a.sentence()}: never read"} for a in areas]
    except Exception as e:  # noqa: BLE001 - a damaged stream is reported, not fatal
        p.skipped.append({"name": "application", "offset": prefix + containers.PREFIX_LENGTH, "length": 0, "reason": f"cannot inflate: {e}"})
    ids = (protected.hdcp_partition_ids() | {0x0107, 0x0109, 0x010A}) - opened.menu_ids(digest)
    closed = {int(a.what[10:14], 16): a for a in leftout.of_spans(data, [(e.address, e.address + e.length, f"partition {e.ident:04x}") for e in entries if e.ident in ids])}
    for e in entries:
        if e.ident == inputchip.IDENT and inputchip.is_released(digest):
            clean = inputchip.blank(data[e.address : e.address + e.length], digest)
            p.regions.append(Region("partition 010f", clean, e.address))
            p.skipped += [{"name": f"010f block {lo:#x}+{hi - lo:#x}", "offset": lo, "length": hi - lo, "reason": "dense data, not read"}
                          for lo, hi, _ in inputchip.closed_spans(digest)]
            continue
        p.skipped.append(_skip(e.ident, e.address, e.length, closed))
    return p


def raw_plan(data: bytes) -> Plan:
    """`--raw`: the whole file as stored, with the boot and PM area and every protected partition set to zero before the scan.
    A file with no partition table has no known protected region and is scanned as it is."""
    lay = layout.scan(data)
    if not lay.entries or lay.prefix is None:
        return Plan("raw-file", [Region("whole file", data, 0)])
    digest = sha256(data)
    ids = (protected.hdcp_partition_ids() | access.NEVER_OPEN) - opened.menu_ids(digest)
    if inputchip.is_released(digest):
        ids = ids - {inputchip.IDENT}  # open but for its closed blocks, which `image_access` lists
    boot = leftout.boot(data, lay.prefix, digest)
    whole = boot[0].start == 0 and boot[0].end >= lay.prefix
    listed = [s for s in access.image_access(data).spans if not s[2].startswith("partition")]
    spans = [*([(0, lay.prefix, "boot-and-pm")] if whole else [(a.start, a.end, a.what) for a in boot]), *access.closed_spans(lay, ids), *listed]
    p = Plan("raw-file", [Region("whole file", access.masked(data, spans), 0)])
    p.skipped = [{"name": why, "offset": a, "length": b - a, "reason": "protected: never read"} for a, b, why in sorted(set(spans))]
    return p


@dataclass
class Hit:
    region: str
    edid: edid.Edid
    blob: bytes  # base block plus the extensions that follow in the same region (may be short: see Edid.length)

    @property
    def complete(self) -> bool:
        return len(self.blob) >= self.edid.length


def hits(p: Plan, limit: int = 512) -> list[Hit]:
    out: list[Hit] = []
    for r in p.regions:
        for e in edid.find(r.data, limit):
            e.region = r.name
            out.append(Hit(r.name, e, r.data[e.offset : e.offset + e.length]))
    return out
