"""Checking and describing an EEPROM backup from its files. No device, and nothing that belongs to one monitor is said."""

from pathlib import Path

from . import regions
from .manifest import Backup, BackupError

# What a backup leaves out, and why. The addresses are those of regions.DENYLIST and the gaps between the regions.
LEFT_OUT = ("the first 2,584 bytes: never examined, and possibly keys",
            "the service data of the unit: identity and date of manufacture",
            "six of the eight descriptions of itself that the monitor sends to a DisplayPort source (HDR, DisplayPort 1.1, PBP)",
            "areas for which no use was seen")


def load(directory: Path) -> Backup:
    """A complete backup in which every region still matches its hash. Raises BackupError."""
    backup = Backup.load(directory)
    if found := _problems(backup):
        raise BackupError(f"{directory} is not a usable backup: {'; '.join(found)}")
    return backup


def _problems(backup: Backup) -> list[str]:
    found = [] if backup.manifest.complete else ["it was never completed"]
    for region in regions.REGIONS:
        try:
            backup.data(region.name)
        except BackupError as e:
            found.append(str(e))
    return found


def problems(directory: Path) -> list[str]:
    try:
        return _problems(Backup.load(directory))
    except BackupError as e:
        return [str(e)]


def left_out() -> list[str]:
    total = regions.EEPROM_SIZE - sum(r.length for r in regions.REGIONS)
    return [f"NOT in the backup, {total:,} of {regions.EEPROM_SIZE:,} bytes:", *(f"  - {text}" for text in LEFT_OUT)]


def info(directory: Path) -> list[str]:
    try:
        doc = Backup.load(directory).manifest
    except BackupError as e:
        return [str(e)]
    firmware = f"{doc.firmware:#06x}" if doc.firmware is not None else "not known"
    out = [f"EEPROM backup of the monitor labelled {doc.label!r}" if doc.label else "EEPROM backup, made without a label",
           f"  taken       {doc.created:%Y-%m-%d %H:%M}", f"  model       {doc.model or 'not noted'}, firmware number {firmware}",
           f"  complete    {'yes' if doc.complete else 'NO'}", "  regions"]
    for r in regions.REGIONS:
        entry = doc.ranges.get(r.name)
        state = "missing" if entry is None else "read twice, equal" if entry.verified else "the two reads differ"
        out.append(f"    {r.name:26} {r.length:6} bytes  {state}")
    return [*out, "", *left_out()]
