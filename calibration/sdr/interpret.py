"""Offline reading of a CAL1/CAL2 backup: what the stored stages do. No device access.

Input is a folder written by `backup` (read by messages: the values, without the stages' on/off flags) and/or a slot from
a folder written by `fwtool backup eeprom` (the stored record itself: flags, grid, date).

Stage order (de-gamma, matrix, gamma, final LUT) and linear interpolation are inferred, as in
fit.py. Anything about light on screen also needs the panel's native primaries and response,
which no backup holds: they are passed in as a `Panel` and labelled with their source.
"""

import json
from pathlib import Path

import numpy as np
from fwtool.eeprom.manifest import Backup, BackupError
from liveloop.cie import rgb_to_xyz
from pydantic import BaseModel, ConfigDict

from . import encode as enc
from . import slots
from .monitor import Refused
from .targets import PRIMARIES, srgb_eotf, srgb_oetf, xy_of

GRID_LENGTH = 0x6798
FLAG_NAMES = {1: "final", 2: "degamma", 3: "gamma", 9: "matrix", 10: "brightness",
              11: "contrast"}
CHANNELS = "RGB"
SPACES = {"sRGB / Rec.709": "srgb", "Display P3 / DCI-P3": "display-p3",
          "Adobe RGB": "adobe-rgb", "Rec.2020": "rec2020"}
NEAR_XY = 0.01  # a mapped primary this close counts as that standard's primary
CURVES = {
    "straight line": lambda x: x,
    "sRGB decode": srgb_eotf,
    "sRGB encode": srgb_oetf,
    **{f"power {g}": (lambda x, g=g: x**g) for g in (1.8, 2.0, 2.2, 2.4, 2.6)},
    **{f"power 1/{g}": (lambda x, g=g: x ** (1 / g)) for g in (1.8, 2.0, 2.2, 2.4, 2.6)},
}


# -- inputs -------------------------------------------------------------------------------------

class Panel(BaseModel):
    """The panel with every stage passed through."""

    primaries: tuple[tuple[float, float], tuple[float, float], tuple[float, float]]
    white: tuple[float, float]
    gamma: float = 2.2
    source: str

    def to_xyz(self) -> np.ndarray:
        return rgb_to_xyz(self.primaries, self.white)


def panel_from_edid(path: Path) -> Panel:
    d = path.read_bytes()
    if len(d) < 128 or d[:8] != bytes([0, 255, 255, 255, 255, 255, 255, 0]):
        raise Refused(f"{path} is not an EDID")
    low = d[25] << 8 | d[26]
    xy = [((d[27 + i] << 2) | (low >> (14 - 2 * i) & 3)) / 1024 for i in range(8)]
    return Panel(primaries=((xy[0], xy[1]), (xy[2], xy[3]), (xy[4], xy[5])),
                 white=(xy[6], xy[7]), gamma=(d[23] + 100) / 100 if d[23] != 255 else 2.2,
                 source=f"EDID {path.name} (what the monitor declares, not a measurement)")


class DateRecord(BaseModel):
    """Written by F0 40 and returned by F1 40 (handler 0x2088be): day, month, year, hour,
    minute. In EEPROM the order is year, month, day, hour, minute. The firmware stores the year
    byte as sent; reading it as 20yy follows Dell's program."""

    raw: str
    text: str

    @classmethod
    def of(cls, raw: bytes, year: int, month: int, day: int, hour: int, minute: int):
        if not any((year, month, day, hour, minute)):
            text = "none (all zero: never written, or erased)"
        elif 1 <= month <= 12 and 1 <= day <= 31 and hour < 24 and minute < 60:
            text = f"20{year:02d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"
        else:
            text = "not a date (never programmed, or not this format)"
        return cls(raw=raw.hex(" "), text=text)


def date_from_reply(body: bytes) -> DateRecord:
    """F1 40 <slot> reply: F1 40 status slot day month year hour minute."""
    if len(body) != 9 or body[:2] != bytes([0xF1, enc.SUB_DATE]):
        return DateRecord(raw=body.hex(" "), text="unreadable reply")
    day, month, year, hour, minute = body[4:9]
    return DateRecord.of(body, year, month, day, hour, minute)


def date_from_summary(entry: bytes) -> DateRecord:
    """One 7-byte EEPROM summary entry; the last two bytes are not written by F0 40."""
    return DateRecord.of(entry, *entry[:5])


class Slot(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    label: str
    slot: int
    sections: dict[str, np.ndarray]
    flags: list[int] | None = None  # the record's 14 stage flags, if an EEPROM record was given
    record_valid: bool | None = None
    grid: str | None = None
    date: DateRecord | None = None
    same_as_other: bool | None = None
    warnings: list[str] = []

    def enabled(self, name: str) -> bool | None:
        if self.flags is None:
            return None
        flag = next(i for i, n in FLAG_NAMES.items() if n == name)
        return bool(self.record_valid) and self.flags[flag] == 1


def record_sections(record: bytes) -> dict[str, np.ndarray]:
    """The record's bytes as stored, whether or not a stage is switched on (little endian)."""
    sections = {}
    for name, t in enc.TABLES.items():
        raw = record[t.record_offset : t.record_offset + 3 * t.channel_bytes]
        sections[name] = np.frombuffer(raw, "<u2").astype(np.uint16).reshape(3, t.entries)
    raw = record[enc.MATRIX_OFFSET : enc.MATRIX_OFFSET + 18]
    sections["matrix"] = np.frombuffer(raw, "<i2").astype(np.int16)
    sections["brightness"] = np.array(record[enc.BRIGHTNESS_OFFSET])
    sections["contrast"] = np.array(record[enc.CONTRAST_OFFSET])
    return sections


def _add_record(slot: Slot, record: bytes) -> None:
    slot.flags = list(record[:14])
    count = sum(1 for b in slot.flags if b == 1)
    slot.record_valid = count != 0 and count == record[14]


def load_backup_dir(path: Path) -> Slot:
    try:
        number = int(json.loads((path / "manifest.json").read_text())["slot"])
    except (OSError, KeyError, ValueError, TypeError) as e:
        raise Refused(f"unusable backup {path}: {e}") from e
    saved = slots.load_backup(path, number)
    slot = Slot(label=f"CAL{number} ({path.name})", slot=number, sections=saved.sections,
                same_as_other=saved.same_as_other,
                date=date_from_reply(bytes.fromhex(saved.date_record)))
    if saved.record is not None:
        _add_record(slot, saved.record)
    return slot


def load_eeprom(path: Path, number: int) -> Slot:
    name = f"cal_slot{number - 1}"
    try:
        backup = Backup.load(path)
        data = backup.data(name)
        slot = Slot(label=f"CAL{number} (EEPROM {path.name})", slot=number,
                    sections=record_sections(data))
        _add_record(slot, data[: enc.RECORD_SIZE])
        length = int.from_bytes(data[enc.RECORD_SIZE : enc.RECORD_SIZE + 2], "little")
        slot.grid = ("present" if length == GRID_LENGTH else
                     "none (invalidated or never written)" if length == 0xFFFF else
                     f"unexpected length {length:#06x}")
        if "cal_summaries" in backup.manifest.ranges:
            start = 7 * (number - 1)
            slot.date = date_from_summary(backup.data("cal_summaries")[start : start + 7])
    except BackupError as e:
        raise Refused(str(e)) from e
    return slot


def merge(reads: Slot, eeprom: Slot) -> Slot:
    """F1 reads, with the flags, grid and date of the EEPROM record of the same slot."""
    if reads.slot != eeprom.slot:
        raise Refused("the two backups are of different slots")
    merged = reads.model_copy(update={
        "label": f"{reads.label} + {eeprom.label}", "flags": eeprom.flags,
        "record_valid": eeprom.record_valid, "grid": eeprom.grid,
        "date": reads.date or eeprom.date, "warnings": []})
    for name in FLAG_NAMES.values():
        if eeprom.enabled(name) and not np.array_equal(reads.sections[name],
                                                       eeprom.sections[name]):
            merged.warnings.append(f"{name}: the monitor's reads differ from the EEPROM record")
    return merged


# -- analysis -----------------------------------------------------------------------------------

class Channel(BaseModel):
    start: int
    end: int
    falls: int  # steps that go down
    over_scale: int  # entries above the value meaning 1.0
    flat_start: int  # leading entries stuck at 0 after the first
    flat_end: int  # entries stuck at the maximum before the last


class Curve(BaseModel):
    name: str
    entries: int
    scale: int
    channels: list[Channel]
    identity: bool
    nearest: str
    rms: float  # of full scale, shape only (each channel divided by its end value)
    max_error: float
    max_at: int
    power: float | None  # best single power law through the mean shape
    balance: float  # largest difference between channels, of full scale

    @property
    def usable(self) -> bool:
        return all(c.falls == 0 and c.over_scale == 0 and c.end > c.start
                   for c in self.channels)


def hardware_values(name: str, codes: np.ndarray) -> np.ndarray:
    """(3, n) fractions of full scale at the entries the hardware uses."""
    values = np.asarray(codes, dtype=float) / enc.TABLES[name].scale
    return values[:, ::4] if name == "degamma" else values


def entry_inputs(name: str, n: int) -> np.ndarray:
    """The input (0..1) each table entry stands for."""
    if name == "final":
        return np.minimum(np.arange(n) / enc.FINAL_ONE, 1)
    return np.arange(n) / (n - 1)


def analyse_curve(name: str, codes: np.ndarray) -> Curve:
    table = enc.TABLES[name]
    used = codes[:, ::4] if name == "degamma" else codes
    used = used.astype(int)
    values = hardware_values(name, codes)
    n = values.shape[1]
    x = entry_inputs(name, n)
    channels = []
    for row in used:
        low = int(np.argmax(row != 0)) if row.any() else n
        high = int(np.argmax(row == row.max()))
        channels.append(Channel(
            start=int(row[0]), end=int(row[-1]), falls=int((np.diff(row) < 0).sum()),
            over_scale=int((row > table.limit).sum()), flat_start=max(low - 1, 0),
            flat_end=n - 1 - high))
    ends = values[:, -1:]
    shape = (values / np.where(ends > 0, ends, 1)).mean(axis=0)
    errors = {label: shape - f(x) for label, f in CURVES.items()}
    nearest = min(errors, key=lambda k: np.sqrt(np.mean(errors[k] ** 2)))
    at = int(np.argmax(np.abs(errors[nearest])))
    mid = (x > 0) & (shape > 0.01) & (x < 1)
    powers = np.arange(0.2, 4.0005, 0.005)
    power = (float(powers[np.argmin([np.mean((x[mid] ** g - shape[mid]) ** 2) for g in powers])])
             if mid.sum() > 8 else None)
    ideal = np.rint(x * table.scale)
    return Curve(
        name=name, entries=n, scale=table.scale, channels=channels,
        identity=bool(np.all(np.abs(used - ideal) <= 1)), nearest=nearest,
        rms=float(np.sqrt(np.mean(errors[nearest] ** 2))),
        max_error=float(np.abs(errors[nearest]).max()), max_at=at, power=power,
        balance=float(np.ptp(values, axis=0).max()))


class Matrix(BaseModel):
    values: list[list[float]]
    identity: bool
    empty: bool
    row_sums: list[float]  # drive each output needs for white; above 1 clips
    negative: float  # most negative coefficient
    mapped: list[tuple[float, float]] | None = None  # xy of input R, G, B
    mapped_white: tuple[float, float] | None = None
    target: str | None = None
    target_error: float | None = None  # largest xy distance of the three primaries


def _xy(xyz: np.ndarray) -> tuple[float, float] | None:
    return xy_of(xyz) if np.sum(xyz) > 1e-9 else None


def analyse_matrix(codes: np.ndarray, panel: Panel) -> Matrix:
    m = np.asarray(codes, dtype=float).reshape(3, 3) / enc.MATRIX_ONE
    result = Matrix(values=m.tolist(), identity=bool(np.allclose(m, np.eye(3), atol=1.5 / 1024)),
                    empty=not m.any(), row_sums=m.sum(axis=1).tolist(), negative=float(m.min()))
    combined = panel.to_xyz() @ m
    mapped = [_xy(combined[:, c]) for c in range(3)]
    white = _xy(combined @ np.ones(3))
    if None in mapped or white is None:
        return result
    result.mapped, result.mapped_white = mapped, white
    candidates = {label: PRIMARIES[key] for label, key in SPACES.items()}
    candidates["the panel's own primaries"] = panel.primaries
    distance = {label: float(max(np.hypot(*np.subtract(a, b)) for a, b in zip(mapped, p)))
                for label, p in candidates.items()}
    result.target = min(distance, key=distance.get)
    result.target_error = distance[result.target]
    return result


def response(slot_sections: dict, rgb: np.ndarray, enabled=lambda name: None) -> np.ndarray:
    """Panel drive (3, n) for input code values (3, n) in 0..1 through the stored stages.
    A stage known to be off is skipped; an unknown one is assumed on."""
    flags, blank = enabled, {n for n in ("degamma", "gamma", "final")
                              if n in slot_sections and not np.any(slot_sections[n])}

    def enabled(name):  # an all-zero table with no flag is taken to be off, as in the verdict
        return False if flags(name) is None and name in blank else flags(name)

    v = np.asarray(rgb, dtype=float)
    for name in ("degamma", "matrix", "gamma", "final"):
        if enabled(name) is False:
            continue
        if name == "matrix":
            m = slot_sections["matrix"].reshape(3, 3) / enc.MATRIX_ONE
            v = np.clip(m @ v, 0, 1)
        else:
            table = np.clip(hardware_values(name, slot_sections[name]), 0, 1)
            x = entry_inputs(name, table.shape[1])
            v = np.array([np.interp(v[c], x, table[c]) for c in range(3)])
    return v


class Grey(BaseModel):
    """The whole slot applied to greys; light assumes the panel is a pure power law."""

    drive_at: dict[int, list[float]]
    nearest: str
    rms: float
    power: float
    white_xy: tuple[float, float] | None
    white_fraction: float  # of the panel's maximum luminance


def analyse_grey(slot: Slot, panel: Panel) -> Grey:
    codes = np.arange(256) / 255
    drive = response(slot.sections, np.tile(codes, (3, 1)), slot.enabled)
    xyz = panel.to_xyz() @ drive**panel.gamma
    y = xyz[1]
    shape = y / y[-1] if y[-1] > 0 else y
    targets = {"sRGB": srgb_eotf(codes), **{f"gamma {g}": codes**g for g in (1.8, 2.0, 2.2,
                                                                           2.4, 2.6)}}
    rms = {k: float(np.sqrt(np.mean((shape - v) ** 2))) for k, v in targets.items()}
    nearest = min(rms, key=rms.get)
    powers = np.arange(0.2, 4.0005, 0.005)
    power = float(powers[np.argmin([np.mean((codes**g - shape) ** 2) for g in powers])])
    return Grey(drive_at={c: [float(v) for v in drive[:, c]] for c in (0, 64, 128, 192, 255)},
                nearest=nearest, rms=rms[nearest], power=power,
                white_xy=_xy(xyz[:, -1]), white_fraction=float(y[-1]))


class Report(BaseModel):
    label: str
    panel: Panel
    curves: dict[str, Curve]
    matrix: Matrix
    grey: Grey
    brightness: int
    contrast: int
    verdict: str


def verdict(slot: Slot, curves: dict[str, Curve], matrix: Matrix) -> str:
    if slot.record_valid is False:
        return ("The EEPROM record has no valid flags: the slot is empty or erased. The monitor "
                "loads none of it; table bytes below are leftovers.")
    # Dell's program never writes some tables. With no flags, an all-zero one is most likely unused.
    unused = [n for n, c in curves.items()
              if slot.enabled(n) is None and all(ch.start == ch.end == 0 for ch in c.channels)]
    if unused and len(unused) < len(curves):
        rest = slot, {n: c for n, c in curves.items() if n not in unused}, matrix
        return (f"{', '.join(unused)} is all zero and is taken to be switched off (the on/off "
                f"flags are not in this backup, so this is inferred). Judging the rest: "
                f"{verdict(*rest)}")
    bad = [n for n, c in curves.items() if not c.usable and slot.enabled(n) is not False]
    if matrix.empty and slot.enabled("matrix") is not False:
        bad.append("matrix")
    if bad:
        return (f"Not a usable calibration: {', '.join(bad)} is zero, falling or out of range. "
                "Probably never written, or stale memory.")
    if all(c.identity for c in curves.values()) and matrix.identity:
        return "Pass-through: every stage is identity. No calibration."
    standard = all(c.identity or (c.rms < 0.001 and c.balance < 0.001) for c in curves.values())
    if standard and matrix.identity:
        return "Standard curves only, the same on all channels: no sign of a measured calibration."
    if standard:
        return ("Standard curves with a colour matrix: a gamut preset, or a calibration that only "
                "changed the matrix.")
    return ("Has non-standard curves: looks like a measured calibration or other custom data "
            "(the data cannot say who made it or whether it is accurate).")


def analyse(slot: Slot, panel: Panel) -> Report:
    curves = {name: analyse_curve(name, slot.sections[name]) for name in enc.TABLES}
    matrix = analyse_matrix(slot.sections["matrix"], panel)
    return Report(label=slot.label, panel=panel, curves=curves, matrix=matrix,
                  grey=analyse_grey(slot, panel), brightness=int(slot.sections["brightness"]),
                  contrast=int(slot.sections["contrast"]),
                  verdict=verdict(slot, curves, matrix))
