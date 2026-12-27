"""Read the allowlisted EEPROM regions, or the values readable without factory mode."""

import json
from pathlib import Path

import structlog

from .. import private
from . import protocol, regions
from .device import Monitor
from .manifest import MANIFEST, Entry, Manifest, sha256, slot_header_ok
from .protocol import BadReply
from .validate import manager_record_state

log = structlog.stdlib.get_logger()

MODEL = "Dell UP2718Q"


def _new(out: Path) -> None:
    if out.exists():
        raise FileExistsError(f"{out} exists already")
    private.make(out)


def _firmware_version(monitor: Monitor) -> int | None:
    try:
        return monitor.get_vcp(0xC9)[2]
    except (BadReply, TimeoutError) as e:
        log.warning("Could not read the firmware version", error=str(e))
        return None


def backup_eeprom(monitor: Monitor, out: Path, label: str | None = None) -> Manifest:
    """Read every region twice. A .bin is written only when both passes agree."""
    # Probe first: if the gate is closed nothing else (beyond selecting bank 0) is sent.
    monitor.read_eeprom(regions.BY_NAME["factory_bytes"].start, 1)
    monitor.verify_bank_select()
    manifest = Manifest(firmware=_firmware_version(monitor), label=label, model=MODEL if label else None)
    _new(out)
    try:
        for region in regions.REGIONS:
            log.info("Reading region", region=region.name, offset=hex(region.start),
                     length=region.length)
            first, second = (monitor.read_range(region.start, region.length, step)
                             for step in monitor.config.pass_chunks)
            entry = Entry(offset=region.start, length=region.length, verified=first == second,
                          sha256=sha256(first))
            if first == second:
                private.write_new(out / f"{region.name}.bin", first)
                if len(set(first)) == 1:
                    entry.warning = f"every byte is {first[0]:#04x}"
                if region.name == "manager_record" and manager_record_state(first) == "foreign":
                    entry.warning = "foreign bytes: the slot manager will not write here"
                if region.name.startswith("cal_slot"):
                    entry.record_header_valid = slot_header_ok(first)
            else:
                private.write_new(out / f"{region.name}.pass1.UNVERIFIED.bin", first)
                private.write_new(out / f"{region.name}.pass2.UNVERIFIED.bin", second)
                entry.differing_bytes = sum(a != b for a, b in zip(first, second))
                log.error("Read passes differ", region=region.name,
                          differing_bytes=entry.differing_bytes)
            manifest.ranges[region.name] = entry
        manifest.complete = all(e.verified for e in manifest.ranges.values())
    finally:
        private.write_new(out / MANIFEST, (manifest.model_dump_json(indent=2, exclude_none=True) + "\n").encode())
        try:
            monitor.select_bank(0)
        except Exception as e:  # do not hide the original error
            log.warning("Could not reset the bank flag, a power cycle clears it", error=str(e))
    return manifest


def read_values(monitor: Monitor, dell: bool) -> dict:
    values: dict = {"vcp": {}, "dell": {}}
    for code in protocol.VCP_CODES:
        try:
            result, maximum, current = monitor.get_vcp(code)
            values["vcp"][f"{code:02X}"] = {"result": result, "max": maximum, "current": current}
        except (BadReply, TimeoutError) as e:
            values["vcp"][f"{code:02X}"] = {"error": str(e)}
    if dell:
        for name in protocol.F1_READS:
            try:
                values["dell"][name] = monitor.dell_read(name).hex(" ")
            except (BadReply, TimeoutError) as e:
                values["dell"][name] = f"error: {e}"
    return values


def backup_values(monitor: Monitor, out: Path, dell: bool) -> dict:
    values = read_values(monitor, dell)
    _new(out)
    private.write_new(out / "values.json", (json.dumps(values, indent=2) + "\n").encode())
    log.info("Settings noted", saved_in=str(out))
    return values
