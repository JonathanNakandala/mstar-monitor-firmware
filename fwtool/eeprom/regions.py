"""Every EEPROM address this package knows. The only place that says what may be read or written.

DENYLIST: never read, never written. REGIONS: the allowlist; anything outside it is refused too.
"""

from pydantic import BaseModel, ConfigDict, model_validator

EEPROM_SIZE = 0x20000
SLOT_HEADER = 15  # 14 enable flags and their count (0x208793)
LUT_RECORD = 0x3640  # the grid, and its u16 length, start here within a slot


class Span(BaseModel):
    """A half-open range of EEPROM offsets."""

    model_config = ConfigDict(frozen=True)

    start: int
    length: int
    why: str = ""

    @property
    def end(self) -> int:
        return self.start + self.length

    def overlaps(self, start: int, length: int) -> bool:
        return start < self.end and self.start < start + length

    def contains(self, offset: int) -> bool:
        return self.start <= offset < self.end


# The serial data returned by Dell F1 44 has no offset
# here: it is inferred to lie in the service fields, and F1 44 is never sent.
DENYLIST = (
    Span(start=0x0000, length=0x418, why="not identified, off limits"),
    Span(start=0x0020, length=0x20, why="not identified, off limits"),
    Span(start=0x0600, length=0x418, why="not identified, off limits"),
    # 0x0CEB..0x0D99 inclusive: identity, counters and the stored EDID block sums
    Span(start=0x0CEB, length=0xAF, why="service fields (unit identity, counters, EDID block sums)"),
)


class Denied(ValueError):
    """An address that must not be touched."""


def check_not_denied(start: int, length: int) -> None:
    for span in DENYLIST:
        if span.overlaps(start, length):
            raise Denied(f"{start:#07x}+{length} touches the denylist: {span.why}")


class Region(Span):
    """An allowlisted range. `masked` bytes are backed up but never written."""

    name: str
    restorable: bool = True
    masked: tuple[Span, ...] = ()
    write_last: tuple[Span, ...] = ()  # validity markers: written after everything else

    @model_validator(mode="after")
    def _inside_bounds(self) -> "Region":
        check_not_denied(self.start, self.length)
        if self.start < 0 or self.length <= 0 or self.end > EEPROM_SIZE:
            raise ValueError(f"{self.name}: outside the EEPROM")
        for span in (*self.masked, *self.write_last):
            if not (self.start <= span.start and span.end <= self.end):
                raise ValueError(f"{self.name}: sub-range outside the region")
        return self

    def is_masked(self, offset: int) -> bool:
        return any(span.contains(offset) for span in self.masked)

    def is_marker(self, offset: int) -> bool:
        return any(span.contains(offset) for span in self.write_last)


def _slot(name: str, start: int) -> Region:
    return Region(
        name=name, start=start, length=0x9DEC, why="calibration slot: LUT record and grid",
        write_last=(Span(start=start, length=SLOT_HEADER),
                    Span(start=start + LUT_RECORD, length=2)),
    )


REGIONS: tuple[Region, ...] = (
    Region(
        name="factory_bytes", start=0x0C00, length=0x3B,
        why="boot marker, factory gains and luminance levels",
        masked=(Span(start=0x0C01, length=4, why="saved by the firmware on its own"),),
        write_last=(Span(start=0x0C00, length=1),),  # not 0x27 at boot: factory data overwritten
    ),
    Region(
        name="settings_flags_brightness", start=0x0C3B, length=0xB0,
        why="flag words, input, per-input brightness",
        masked=(Span(start=0x0C3B, length=8, why="flag words c3b-c41: factory-mode values"),),
    ),
    # DisplayPort EDID of the two SDR slots (0x0DB2 + 0x100*n, n = 1 and 5).
    # Block 0 (0x80 bytes, serial data inside) is stageable only with the guard below: a restore
    # refuses it unless it is a whole EDID base block with the header and a right checksum
    # (edid_block_problem). The last byte of each block is the checksum: the firmware serves its
    # built-in default while it is wrong, so it is written last.
    Region(name="edid_dp_a_sdr_blk0", start=0x0EB2, length=0x80,
           why="DP A SDR EDID, block 0 (guarded: header and checksum must be right)",
           write_last=(Span(start=0x0F31, length=1),)),
    Region(name="edid_dp_a_sdr_ext", start=0x0F32, length=0x80,
           why="DP A SDR EDID, extension block",
           write_last=(Span(start=0x0FB1, length=1),)),
    Region(name="edid_dp_b_sdr_blk0", start=0x12B2, length=0x80,
           why="DP B SDR EDID, block 0 (guarded: header and checksum must be right)",
           write_last=(Span(start=0x1331, length=1),)),
    Region(name="edid_dp_b_sdr_ext", start=0x1332, length=0x80,
           why="DP B SDR EDID, extension block",
           write_last=(Span(start=0x13B1, length=1),)),
    Region(name="block_17eb", start=0x17EB, length=0x300,
           why="unidentified; written by the boot defaults path"),
    Region(name="settings_picture", start=0x1CEB, length=0x230, why="per window/input settings"),
    Region(name="settings_contrast", start=0x1F1B, length=0x10, why="contrast"),
    Region(name="factory_grid", start=0x1F5B, length=0x67AC, why="factory uniformity grid"),
    Region(name="factory_tables", start=0x8707, length=0xF8A,
           why="factory per-preset LUTs and matrices"),
    Region(name="unidentified_9691", start=0x9691, length=0x101, restorable=False,
           why="probably the output curve copy; stock can rewrite it (0x204a1b), so backup only"),
    _slot("cal_slot0", 0x9792),
    _slot("cal_slot1", 0x1357E),
    Region(name="cal_summaries", start=0x1D36A, length=14, why="CAL date records, 7 bytes each",
           write_last=(Span(start=0x1D36A, length=14),)),
    # Read so that it can be checked for ff before a first flash. Stock does not use it. A lost bank select reads 0x0ff00, inside cal_slot0.
    Region(name="loader_record", start=0x1FF00, length=6, restorable=False,
           why="fallback loader's attempt record; erased (ff) on a unit that never ran the loader"),
    # The slot manager's record of the copy it set aside. Backup only, like the
    # loader's: a restored old record would set a copy aside again. A lost bank select reads 0x0ff10,
    # inside cal_slot0.
    Region(name="manager_record", start=0x1FF10, length=8, restorable=False,
           why="slot manager's set-aside record; erased (ff) unless it has set a copy aside"),
)
BY_NAME = {region.name: region for region in REGIONS}

EDID_HEADER = bytes([0, 255, 255, 255, 255, 255, 255, 0])
EDID_BLOCK0 = frozenset(r.name for r in REGIONS if r.name.endswith("_blk0"))


def edid_block_problem(name: str, data: bytes) -> str | None:
    """Why `data` may not be written to the EDID region `name`, or None. Block 0 must be 128 bytes
    with the EDID header, version 1 and a checksum of 0 mod 256; the extension block must start
    with tag 0x02 and also sum to 0. Other regions are not judged here."""
    if name not in EDID_BLOCK0 and not (name.startswith("edid_") and name.endswith("_ext")):
        return None
    if len(data) != 0x80:
        return f"{name}: {len(data)} bytes, not 128"
    if sum(data) % 256:
        return f"{name}: checksum is wrong (sum {sum(data) % 256:#04x}, must be 0)"
    if name in EDID_BLOCK0 and (data[:8] != EDID_HEADER or data[18] != 1):
        return f"{name}: not an EDID 1.x base block (header or version)"
    if name not in EDID_BLOCK0 and data[0] != 0x02:
        return f"{name}: not a CTA extension block (tag {data[0]:#04x})"
    return None


def region_of(start: int, length: int) -> Region:
    """The allowlisted region that holds the whole range; refuses everything else."""
    check_not_denied(start, length)
    if length >= 1:
        for region in REGIONS:
            if region.start <= start and start + length <= region.end:
                return region
    raise ValueError(f"{start:#07x}+{length} is outside the allowlist")


def check_read(offset: int, count: int) -> None:
    check_transfer(offset, count)
    region_of(offset, count)


def check_write(offset: int, count: int) -> None:
    check_transfer(offset, count)
    region = region_of(offset, count)
    if not region.restorable:
        raise ValueError(f"{region.name} is backup only")
    if any(region.is_masked(o) for o in range(offset, offset + count)):
        raise ValueError(f"{offset:#07x}+{count} covers bytes that are never written")


def check_transfer(offset: int, count: int) -> None:
    # The firmware takes up to 32 bytes; a transfer must stay within one 64 KiB bank.
    if not 1 <= count <= 32 or offset >> 16 != (offset + count - 1) >> 16:
        raise ValueError(f"bad transfer size {count} at {offset:#x}")


def chunks(start: int, length: int, step: int):
    """(offset, count) pairs covering a range without crossing a 64 KiB boundary."""
    offset, end = start, start + length
    while offset < end:
        count = min(step, end - offset, 0x10000 - (offset & 0xFFFF))
        yield offset, count
        offset += count
