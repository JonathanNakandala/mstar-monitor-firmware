"""Write selected regions of a backup back with C0 02: only bytes that differ, each read back.

Order of checks: the backup, factory mode, firmware version, unit anchors, bank select, two equal
reads of the current contents. Nothing is written before all of them pass.
"""

import json
from collections.abc import Callable
from pathlib import Path

import structlog
from pydantic import BaseModel, ConfigDict

from .. import private
from . import regions, validate
from .device import Monitor
from .manifest import Backup, slot_header_ok
from .protocol import BadReply
from .regions import Region

log = structlog.stdlib.get_logger()

BOOT_MARKER = validate.BOOT_MARKER

# Per-unit factory data that is not identity: used to tell whether a backup is from this monitor.
ANCHORS: dict[str, tuple[tuple[int, int], ...]] = {
    "factory_bytes": ((0x0C11, 0x20),),
    "factory_grid": ((0x1F5B, 32), (0x4000, 32), (0x8600, 32)),
    "factory_tables": ((0x8707, 32), (0x8C00, 32), (0x9600, 32)),
}


class Refused(Exception):
    """The restore will not go ahead."""


class Change(BaseModel):
    """A contiguous run of differing, writable bytes."""

    model_config = ConfigDict(frozen=True)

    region: str
    offset: int
    old: bytes
    new: bytes
    marker: bool


class Plan(BaseModel):
    selected: tuple[str, ...]
    current: dict[str, bytes]
    wanted: dict[str, bytes]
    changes: tuple[Change, ...]

    @property
    def byte_count(self) -> int:
        return sum(len(c.new) for c in self.changes)


def select_regions(names: list[str]) -> list[Region]:
    if not names:
        raise Refused("name at least one region with --region")
    unknown = sorted(set(names) - set(regions.BY_NAME))
    if unknown:
        raise Refused(f"unknown region: {', '.join(unknown)}")
    chosen = [region for region in regions.REGIONS if region.name in names]
    backup_only = [r.name for r in chosen if not r.restorable]
    if backup_only:
        raise Refused(f"backup only, never written: {', '.join(backup_only)}")
    return chosen


def check_edid(wanted: dict[str, bytes], current: dict[str, bytes]) -> None:
    """Refuse to write an EDID block that is not valid. A region that already holds the backup's
    bytes is not written, so an erased block (no stored EDID) does not block a restore."""
    for name, data in wanted.items():
        problem = None if current.get(name) == data else regions.edid_block_problem(name, data)
        if problem:
            raise Refused(f"EDID block not written: {problem}")


def load_wanted(backup: Backup, chosen: list[Region], edid: bool = True) -> dict[str, bytes]:
    """The backup's bytes, refused if they must never be written. `edid=False` leaves the EDID
    check to `check_edid`, once the monitor's contents are known."""
    wanted = {region.name: backup.data(region.name) for region in chosen}
    broken = validate.problems(wanted)
    if broken:
        raise Refused("values that must never be written: " + "; ".join(broken))
    if edid:
        check_edid(wanted, {})
    for name, data in wanted.items():
        if name.startswith("cal_slot") and not slot_header_ok(data):
            log.warning("Backup slot has no valid header, it will read as uncalibrated",
                        region=name)
    return wanted


def check_same_unit(monitor: Monitor, backup: Backup, selected: set[str]) -> None:
    """Factory data must match, except in regions about to be restored."""
    matched = []
    for name, spans in ANCHORS.items():
        region = regions.BY_NAME[name]
        data = backup.data(name)
        same, informative = True, False
        for offset, length in spans:
            saved = data[offset - region.start : offset - region.start + length]
            informative |= len(set(saved)) > 1
            same &= monitor.read_range(offset, length) == saved
        if same and informative:
            matched.append(name)
        elif not same and name not in selected:
            raise Refused(f"{name} on the monitor differs from the backup: wrong unit, or it "
                          "changed (select it for restore only if you know it was damaged)")
    if not matched:
        raise Refused("no factory data on the monitor matches the backup: cannot show that the "
                      "backup belongs to this unit")
    log.info("Backup matches this unit", anchors=matched)


def _runs(region: Region, current: bytes, wanted: bytes) -> list[Change]:
    """Differing, unmasked bytes; markers and ordinary bytes never share a run."""
    runs: list[list[int]] = []
    for i, (old, new) in enumerate(zip(current, wanted, strict=True)):
        offset = region.start + i
        if old == new or region.is_masked(offset):
            continue
        last = runs[-1] if runs else None
        if last and last[-1] == i - 1 and region.is_marker(offset) == region.is_marker(offset - 1):
            last.append(i)
        else:
            runs.append([i])
    return [Change(region=region.name, offset=region.start + r[0], old=current[r[0] : r[-1] + 1],
                   new=wanted[r[0] : r[-1] + 1], marker=region.is_marker(region.start + r[0]))
            for r in runs]


def make_plan(monitor: Monitor, backup: Backup, names: list[str]) -> Plan:
    """Read-only, apart from the bank select."""
    chosen = select_regions(names)
    wanted = load_wanted(backup, chosen, edid=False)
    monitor.read_eeprom(regions.BY_NAME["factory_bytes"].start, 1)  # factory mode gate
    version = monitor.get_vcp(0xC9)[2]
    if backup.manifest.firmware is None:
        raise Refused("the backup does not record a firmware version")
    if version != backup.manifest.firmware:
        raise Refused(f"firmware is {version:#06x}, the backup is from "
                      f"{backup.manifest.firmware:#06x}")
    monitor.verify_bank_select()
    check_same_unit(monitor, backup, set(names))
    current = {}
    for region in chosen:
        first, second = (monitor.read_range(region.start, region.length, step)
                         for step in monitor.config.pass_chunks)
        if first != second:
            raise Refused(f"two reads of {region.name} differ")
        current[region.name] = first
    check_edid(wanted, current)
    changes = [c for r in chosen for c in _runs(r, current[r.name], wanted[r.name])]
    changes.sort(key=lambda c: c.marker)  # stable: all validity markers go last
    return Plan(selected=tuple(r.name for r in chosen), current=current, wanted=wanted,
                changes=tuple(changes))


def show(plan: Plan) -> None:
    for change in plan.changes:
        log.info("Difference", region=change.region, offset=hex(change.offset),
                 length=len(change.new),
                 marker=change.marker)
    for name in plan.selected:
        region = regions.BY_NAME[name]
        skipped = sum(1 for i, (a, b) in enumerate(zip(plan.current[name], plan.wanted[name]))
                      if a != b and region.is_masked(region.start + i))
        log.info("Region summary", region=name,
                 bytes_to_write=sum(len(c.new) for c in plan.changes if c.region == name),
                 differing_but_never_written=skipped)


def save_record(plan: Plan, out: Path) -> None:
    """What was there before, and what will change. Written before the first write."""
    if out.exists():
        raise FileExistsError(f"{out} exists already")
    private.make(out)
    for name, data in plan.current.items():
        private.write_new(out / f"{name}.before.bin", data)
    diff = [{"region": c.region, "offset": c.offset, "old": c.old.hex(), "new": c.new.hex()}
            for c in plan.changes]
    private.write_new(out / "diff.json", (json.dumps(diff, indent=2) + "\n").encode())


def _verify_window(monitor: Monitor, region: Region, offset: int, count: int) -> tuple[int, int]:
    """A read of at least `verify_window` bytes around a write, inside one region and bank."""
    size = max(count, min(monitor.config.verify_window, region.length))
    low = max(region.start, offset & ~0xFFFF)
    high = min(region.end, (offset & ~0xFFFF) + 0x10000)
    size = min(size, high - low)
    return max(low, min(offset, high - size)), size


def _matches(region: Region, start: int, got: bytes, want: bytes) -> bool:
    """Equal, ignoring masked bytes: the firmware may change those on its own."""
    return len(got) == len(want) and all(
        a == b or region.is_masked(start + i) for i, (a, b) in enumerate(zip(got, want)))


def apply(monitor: Monitor, plan: Plan, out: Path, ask: Callable[[str], str]) -> None:
    if not plan.changes:
        log.info("Nothing to write, the monitor already matches the backup")
        return
    phrase = f"RESTORE {plan.byte_count} BYTES"
    if ask(f"This writes the monitor's EEPROM. Type {phrase} to continue: ").strip() != phrase:
        raise Refused("not confirmed")
    save_record(plan, out)
    expected = {name: bytearray(data) for name, data in plan.current.items()}
    written = 0
    monitor.writes_armed = True
    try:
        for change in plan.changes:
            region = regions.BY_NAME[change.region]
            for offset, count in regions.chunks(change.offset, len(change.new),
                                                monitor.config.write_chunk):
                data = change.new[offset - change.offset : offset - change.offset + count]
                try:
                    monitor.write_eeprom(offset, data)
                except (BadReply, TimeoutError) as e:
                    log.warning("No acknowledgement, checking by reading back",
                                offset=hex(offset), error=str(e))
                i = offset - region.start
                expected[region.name][i : i + count] = data
                start, size = _verify_window(monitor, region, offset, count)
                got = monitor.read_range(start, size)
                want = bytes(expected[region.name][start - region.start :][:size])
                if not _matches(region, start, got, want):
                    log.error("Read-back mismatch, stopping", offset=hex(start),
                              length=size, bytes_written=written)
                    raise Refused(f"read-back mismatch at {start:#07x}; stopped")
                written += count
        for name in plan.selected:
            region = regions.BY_NAME[name]
            got = monitor.read_range(region.start, region.length)
            if not _matches(region, region.start, got, bytes(expected[name])):
                raise Refused(f"final read of {name} does not match; do not power off, "
                              "investigate first")
        log.info("Restore written and read back", bytes_written=written)
    finally:
        monitor.writes_armed = False
