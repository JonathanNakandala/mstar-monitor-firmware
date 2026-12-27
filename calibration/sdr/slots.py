"""The CAL1 and CAL2 slots: reading them, backing one up, and judging a stored record from an EEPROM backup.

Two kinds of backup are needed, because each shows what the other does not:

  slot backup     read here by messages. Shows the values the monitor uses now, but not which stages are switched on
  EEPROM backup   made by `fwtool backup eeprom`. Holds the stored record with its switches: the only exact way back

Nothing here writes a calibration. Selecting a preset is remembered by the monitor, like a choice in its menu.
"""

import hashlib
import io
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import structlog
from fwtool import private
from fwtool.eeprom import stored
from fwtool.eeprom.manifest import BackupError

from . import encode as enc
from . import fit
from .monitor import Monitor, Refused

log = structlog.stdlib.get_logger()

FLAGS = {"final": enc.POST.record_flag, "degamma": enc.PRE.record_flag, "gamma": enc.GAMMA.record_flag,
         "matrix": enc.MATRIX_FLAG, "brightness": enc.BRIGHTNESS_FLAG, "contrast": enc.CONTRAST_FLAG}
FLAG_COUNT = 14  # flags at the start of a record; the byte after them holds how many are set


# -- what the monitor reads back ----------------------------------------------------------------

def read_sections(monitor: Monitor, step: int = enc.CHUNK) -> dict[str, np.ndarray]:
    """Every value of the working copy that can be read."""
    sections = {}
    for name, table in enc.TABLES.items():
        log.info("Reading table", table=name, chunk_bytes=step)
        sections[name] = monitor.read_table(table, step)
    sections["matrix"] = np.array(monitor.read_matrix(), dtype=np.int16)
    sections["brightness"] = np.array(monitor.read_level(enc.SUB_BRIGHTNESS))
    sections["contrast"] = np.array(monitor.read_level(enc.SUB_CONTRAST))
    return sections


def same(a: dict, b: dict, names=None) -> bool:
    return a.keys() == b.keys() and all(np.array_equal(a[k], b[k]) for k in names or a)


def choose_slot(monitor: Monitor, slot: int, ask) -> None:
    if monitor.select_by_message:
        monitor.select_slot(slot)
    else:
        ask(f"In the monitor's menu select Color Space > CAL{slot}, then press Enter. ")
        monitor.require_slot(slot)


def reload_slot(monitor: Monitor, slot: int, ask) -> None:
    """Make the monitor load the slot from its settings memory again: the other CAL preset, then this one."""
    for wanted in (3 - slot, slot):
        choose_slot(monitor, wanted, ask)


# -- a stored record ----------------------------------------------------------------------------

def holds_calibration(record: bytes) -> bool:
    """The monitor's own test: some flags are set, and the count after them is right."""
    count = sum(1 for b in record[:FLAG_COUNT] if b == 1)
    return count != 0 and count == record[FLAG_COUNT]


def record_from_eeprom(directory: Path, slot: int, unit: str) -> bytes:
    """The slot's record out of a complete EEPROM backup of the monitor labelled `unit`. fwtool checks the backup: every
    area read twice with the same result, every file unchanged since."""
    try:
        saved = stored.load(directory)
        if saved.manifest.label != unit:
            raise Refused(f"the EEPROM backup is of the monitor {saved.manifest.label!r}, not {unit!r}")
        return saved.data(f"cal_slot{slot - 1}")[: enc.RECORD_SIZE]
    except (BackupError, OSError) as e:
        raise Refused(str(e)) from e


def switched_off(record: bytes) -> list[str]:
    """Stages that are off in the record. A write switches a stage on and no message switches it off, so after a save the old
    state cannot be put back exactly."""
    return [name for name, flag in FLAGS.items() if record[flag] != 1]


def restore_plan(record: bytes) -> dict:
    """The values that put `record` back. Stages that were off are written as pass-through."""
    if len(record) < enc.RECORD_SIZE or not holds_calibration(record):
        raise Refused("that slot held no calibration when the EEPROM backup was made: there is nothing to restore")
    base = fit.identity()
    plan = dict(base.codes(), matrix=np.array(enc.matrix_codes(base.matrix), dtype=np.int16))
    for name, table in enc.TABLES.items():
        if record[table.record_flag] == 1:
            raw = record[table.record_offset : table.record_offset + 3 * table.channel_bytes]
            plan[name] = np.frombuffer(raw, dtype="<u2").astype(np.uint16).reshape(3, table.entries)
    if record[enc.MATRIX_FLAG] == 1:
        raw = record[enc.MATRIX_OFFSET : enc.MATRIX_OFFSET + 18]
        plan["matrix"] = np.frombuffer(raw, dtype="<i2").astype(np.int16)
    for name, offset in (("brightness", enc.BRIGHTNESS_OFFSET), ("contrast", enc.CONTRAST_OFFSET)):
        if record[FLAGS[name]] == 1:
            plan[name] = np.array(record[offset])
    return plan


def check_record_matches(record: bytes, sections: dict) -> None:
    """Every stage that is on in the record must be what the monitor reads back now."""
    plan = restore_plan(record)
    for name, flag in FLAGS.items():
        if record[flag] == 1 and not np.array_equal(plan[name], sections[name]):
            raise Refused(f"{name} in the EEPROM backup differs from what the monitor reads: another slot or monitor, or "
                          "the slot was changed since. Make a new EEPROM backup")


# -- the slot backup ----------------------------------------------------------------------------

@dataclass(frozen=True)
class SlotBackup:
    path: Path
    slot: int
    sections: dict[str, np.ndarray]
    record: bytes | None  # the stored record, when an EEPROM backup was given and the slot was in use
    empty: bool  # the slot held no calibration
    same_as_other: bool
    date_record: str


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def backup(monitor: Monitor, slot: int, out: Path, ask, record: bytes | None = None, never_calibrated: bool = False,
           is_calibrated: bool = False) -> SlotBackup:
    """Read the slot twice, freshly loaded, and store it in the new folder `out`."""
    other = 3 - slot
    choose_slot(monitor, other, ask)
    before = read_sections(monitor)
    choose_slot(monitor, slot, ask)
    first = read_sections(monitor)
    second = read_sections(monitor, step=28)
    if not same(first, second):
        raise Refused("two reads of the slot differ; no backup written")
    date = monitor.date_record(slot)
    # Selecting an empty slot leaves the tables of the slot before it in the working copy.
    leftovers = same(before, first, (*enc.TABLES, "matrix"))
    if record is None:
        if leftovers and not (never_calibrated or is_calibrated):
            raise Refused(f"CAL{slot} reads the same as CAL{other}: one of them holds no calibration, and the reads cannot say "
                          "which. Give an EEPROM backup, which can (--eeprom-backup). For a preview only you can also say "
                          "it yourself: --slot-is-calibrated or --no-previous-calibration")
        empty = never_calibrated
    else:
        empty = not holds_calibration(record)
        if not empty:
            check_record_matches(record, first)
        elif not leftovers:
            raise Refused(f"CAL{slot} is empty in the EEPROM backup, but the monitor reads something in it now. Make a new "
                          "EEPROM backup")
    data = io.BytesIO()
    np.savez(data, **first)
    files = {"sections.npz": data.getvalue()}
    if record is not None and not empty:
        files["record.bin"] = record
    private.make(out.parent)
    if out.exists():
        raise Refused(f"{out} exists already")
    private.make(out)
    for name, content in files.items():
        private.write_new(out / name, content)
    manifest = {"slot": slot, "created": datetime.now().isoformat(timespec="seconds"), "verified": True,
                "date_record": date.hex(), "same_as_other_slot": leftovers, "empty": empty,
                "files": {name: _digest(content) for name, content in files.items()}}
    private.write_new(out / "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())
    return load_backup(out, slot)


def load_backup(path: Path, slot: int) -> SlotBackup:
    """A slot backup whose files are unchanged. Anything else is refused."""
    try:
        manifest = json.loads((path / "manifest.json").read_text())
        if manifest["slot"] != slot or manifest["verified"] is not True:
            raise Refused(f"{path} is not a verified backup of CAL{slot}")
        files = {name: (path / name).read_bytes() for name in manifest["files"]}
        for name, digest in manifest["files"].items():
            if _digest(files[name]) != digest:
                raise Refused(f"backup file {name} was changed")
        with np.load(io.BytesIO(files["sections.npz"])) as data:
            sections = {k: data[k] for k in data.files}
        return SlotBackup(path, slot, sections, files.get("record.bin"), bool(manifest["empty"]),
                          bool(manifest["same_as_other_slot"]), manifest["date_record"])
    except (OSError, KeyError, ValueError) as e:
        raise Refused(f"unusable backup {path}: {e}") from e
