"""The record gate: which experiment records a real write needs, and whether a unit has them.

Applied by default to every write over a transport that does not say it is simulated. Only `fwtool
record` appends records; nothing here writes. Fail closed: no unit, no ledger, an unreadable or
damaged ledger, or a unit that does not match the family's chip all refuse.

The order, judged from the bytes of the change (stages.py), never from a name:

  (codes; steps.py has the names people see)

  E0 E1 E2   identity, rehearsal, scratch sector: before anything else
  E10        stage 0: a proven recovery route. Before any write that could stop the monitor booting
  E11        stage 1 confirmed: the record-select clamp seen working on the panel
  E12        stage 2 confirmed: the fail-safe loader seen working. Before a module or a code copy
  E13..E16   fixes (optional), manager, code copy A, code copy B seen working (ladder.py; asked by noprog.py)
  E17 E18    calibration copy A, B seen working (optional: no other stage waits for them)
  E3 E5      only for the trailer sector, the descriptor sector and a slot header

The one exception is noprog.py: with `--no-programmer`, a write of a stage of its
ladder, or back, is not asked for E10. `required` still names E10; flasher drops it from the answer.
E20 and E21 belong to that route and are not rungs: neither stands for E10 or anything else.
"""

import struct
from collections.abc import Iterable
from pathlib import Path

from . import builder, layout, ledger, slots, stages, steps
from .firmware import ImageError, le32, sha256

SCRATCH_SECTOR = 0xFF0000  # unused flash, far from everything the monitor reads
DESCRIPTOR_SECTOR = 0x10000
TRAILER_SECTOR = 0x2C2000  # what E5 rewrites with its own bytes
SLOT_END = 0x400000  # end of the second slot's window
# What the programmer writes into the scratch sector for E10: not the pattern of E2, which USB writes.
PROGRAMMER_PATTERN = bytes(range(255, -1, -1)) * (layout.SECTOR // 256)
# The page-write practice : one sector of unused flash that
# `--fast-pages` sends as 16 whole-page commands. Not E2 and no rung: `required` asks E0, E1, E2 for it,
# as for any free flash, and no record is made of it (the session journal has the times).
# Why this sector: every landing of a lost or repeated address byte is zero-filled free flash, and a
# repeated 02 lands in the page 0x02a000 of erased padding, whose sector holds no code, so the guard
# forgives it (in block 0x9f that page shares sector 0x29000 with PM code, and a stray there starts an
# emergency rewrite of that sector). A0 is not an opcode the datasheet lists (tests/test_page_scratch.py).
PAGE_SCRATCH_SECTOR = 0xA03000
# Mixed bytes on every page, none of them ff (an ff is not programmed) and no page like another.
PAGE_PATTERN = bytes((i * 167 + (i >> 8) * 59 + 13) % 255 for i in range(layout.SECTOR))
RECOVERY, CLAMP_CONFIRMED, LOADER_CONFIRMED = "E10", "E11", "E12"
VIDEO_ISP, ROUTE_LOG = "E20", "E21"  # noprog.py; deliberately not in ORDER
FIXES_CONFIRMED, MANAGER_CONFIRMED, COPY_A_CONFIRMED, COPY_B_CONFIRMED = "E13", "E14", "E15", "E16"
CALIBRATION_A_SEEN, CALIBRATION_B_SEEN = "E17", "E18"
STAGE_RECORDS = (FIXES_CONFIRMED, MANAGER_CONFIRMED, COPY_A_CONFIRMED, COPY_B_CONFIRMED,
                 CALIBRATION_A_SEEN, CALIBRATION_B_SEEN)  # not in ORDER either
LEFT_OUT = (FIXES_CONFIRMED, CALIBRATION_A_SEEN, CALIBRATION_B_SEEN)  # optional stages (ladder.py): none waits for them
ORDER = ("E0", "E1", "E2", RECOVERY, "E3", "E5", CLAMP_CONFIRMED, LOADER_CONFIRMED)
IDENTITY = ("E0",)  # identity read: needed before any real write run, even one that changes nothing
BASIC = ("E0", "E1", "E2")  # any write beyond the scratch sector
# The trailer sector, the descriptor sector and a slot header.
ALL_WRITES = ("E0", "E1", "E2", RECOVERY, "E3", "E5")
# The identity rewrite of the trailer sector is how E5 is earned; a cut leaves that sector damaged.
REWRITE_NEEDS = ("E0", "E1", "E2", RECOVERY, "E3")
# What must already be recorded (latest record a pass) before a pass of each experiment counts.
BEFORE = {
    "E1": ("E0",), "E2": ("E0", "E1"), RECOVERY: ("E0",), "E3": ("E0", "E1", "E2", RECOVERY),
    "E5": REWRITE_NEEDS, CLAMP_CONFIRMED: ("E0", "E1", "E2", RECOVERY),
    LOADER_CONFIRMED: ("E0", "E1", "E2", RECOVERY, CLAMP_CONFIRMED),
    VIDEO_ISP: ("E0",),
}
for _at, _record in enumerate(STAGE_RECORDS):
    BEFORE[_record] = (*BEFORE[LOADER_CONFIRMED], LOADER_CONFIRMED,
                       *(r for r in STAGE_RECORDS[:_at] if r not in LEFT_OUT))
MEANING = {
    "E0": "identity of the unit: JEDEC id, size, two equal whole-chip reads",
    "E1": "rehearsal with nothing to write: halt, read, release",
    "E2": "scratch sector written and restored",
    RECOVERY: "proven recovery route: an external programmer read, wrote and restored this chip",
    "E3": "first visible patch in an unchecked partition",
    "E5": "identity rewrite of the trailer sector 0x2C2000",
    CLAMP_CONFIRMED: "stage 1 confirmed: the record-select clamp works on the panel",
    LOADER_CONFIRMED: "stage 2 confirmed: the fail-safe loader works on the panel",
    VIDEO_ISP: "ISP answered over the video cable as the monitor was powered on (`fwtool hdmi wait`)",
    FIXES_CONFIRMED: "stage 3 confirmed: the fixes bundle works on the panel",
    MANAGER_CONFIRMED: "stage 4 confirmed: with the menu manager installed the monitor works",
    COPY_A_CONFIRMED: "stage 5 confirmed: code copy A was seen running",
    COPY_B_CONFIRMED: "stage 6 confirmed: code copy B was seen working",
    CALIBRATION_A_SEEN: "stage 7 confirmed: the monitor was seen working with calibration copy A as written or erased",
    CALIBRATION_B_SEEN: "stage 8 confirmed: the same for calibration copy B",
    ROUTE_LOG: "a write was made with --no-programmer (a trail; it allows nothing)",
}


class GateError(Exception):
    """The ledger does not allow this write."""


def required(sectors: Iterable[int], before: bytes, after: bytes, *, commit: bool = False,
             rollback: bool = False) -> tuple[str, ...]:
    """The experiments needed to write `sectors` and so turn `before` into `after`. `rollback`: the
    content is a session's own backup (restore) or the chip as E0 read it (is_original), which never
    waits for a stage to be confirmed, so that a stage that turned out bad can always be taken back."""
    sectors = list(sectors)
    if not sectors:
        return IDENTITY
    if sectors == [SCRATCH_SECTOR] and not commit:
        return ("E0", "E1")
    needs = set(BASIC)
    if any(s < layout.FREE_AREA for s in sectors):  # firmware and data: a cut here can stop the boot
        needs.add(RECOVERY)
    try:
        if commit or DESCRIPTOR_SECTOR in sectors or any(
                layout.write_class(s, locked_span=True).kind == "commit-last" for s in sectors):
            needs |= set(ALL_WRITES)
        checked = bool(builder.boot_critical(before, sectors)) or bool(builder.boot_critical(after, sectors))
        # With the second slot armed (by a programmer) the loader runs what is there.
        if (le32(before, layout.DESCRIPTOR + 0x18) == slots.SLOT_DESCRIPTOR
                and any(layout.FREE_AREA <= s < SLOT_END for s in sectors)):
            checked = True
        if checked:
            needs.add(RECOVERY)
            if not rollback and not stages.is_clamp_change(before, after, sectors):
                needs.add(CLAMP_CONFIRMED)
        # A code copy runs under the manager, which the loader runs: the same as installing a module. Calibration data
        # does not run, but only code in a copy reads it: it is asked for the same.
        if not rollback and (stages.installs_module(after, sectors) or _writes_copy(after, sectors)):
            needs |= {RECOVERY, CLAMP_CONFIRMED, LOADER_CONFIRMED}
    except (ImageError, ValueError, IndexError, struct.error):
        needs = set(ORDER)  # an image whose descriptor cannot be read: ask for everything
    return tuple(e for e in ORDER if e in needs)


def _writes_copy(after: bytes, sectors: list[int]) -> bool:
    """Data (not zeros or erased flash) written into the block of a code copy or a calibration copy."""
    return any(at <= s < at + layout.CODE_COPY_BYTES
               and after[s : s + layout.SECTOR] not in (bytes(layout.SECTOR), b"\xff" * layout.SECTOR)
               for at in (*layout.CODE_COPIES, *range(*layout.CALIBRATION_AREA, layout.CALIBRATION_BYTES)) for s in sectors)


def is_original(label: str | None, image: bytes, directory: Path | None = None) -> bool:
    """Whether `image` is the unit's chip as its latest passing E0 read it. Writing that back is a
    rollback (required), whatever tool path leads to it: a repair, or a lost session."""
    led, _reason = ledger.load_or_empty(directory, label=label)
    reads = [r for r in led.records_for(label) if r["experiment"] == "E0" and r["outcome"] == "pass"]
    return bool(reads) and reads[-1].get("image_sha256") == sha256(image)


def passed(records: list[dict], experiment: str, session_sha256: str | None = None) -> bool:
    """Whether the LATEST record of `experiment` is a pass: a later fail or abort revokes an earlier pass."""
    matching = [r for r in records if r["experiment"] == experiment
                and (session_sha256 is None or r["session_sha256"] == session_sha256)]
    return bool(matching) and matching[-1]["outcome"] == "pass"


def check(label: str | None, experiments: tuple[str, ...], *, family: str, chip: dict,
          directory: Path | None = None) -> None:
    """Raise GateError unless the ledger lets unit `label` do a write that needs `experiments`.
    `chip` is the family profile's chip record (jedec, flash_bytes)."""
    if not label:
        raise GateError("records: a real write needs the monitor's label (--unit LABEL); see `fwtool record --help`")
    try:
        led, reason = ledger.load_or_empty(directory, label=label)
    except OSError as e:
        raise GateError(f"records: the record file cannot be read: {e}") from e
    if reason:
        raise GateError(f"records: the record file is refused: {reason}")
    unit = next((u for u in led.units if u["label"] == label), None)
    if unit is None:
        raise GateError(f"records: nothing is recorded for unit {label!r} ({led.path}); start with two whole reads of the chip "
                        "(`fwtool backup flash`, then `fwtool record two-reads`)")
    if (unit["family"], unit["jedec"], unit["size"]) != (family, chip["jedec"], int(chip["flash_bytes"])):
        raise GateError(f"records: unit {label!r} is recorded as {unit['family']} with chip {unit['jedec']} of "
                        f"{unit['size']} bytes, this write is for {family}")
    if missing := [e for e in experiments if not passed(unit["records"], e)]:
        raise GateError(f"records: no record of {steps.names(missing)} for unit {label!r}: "
                        + "; ".join(f"{steps.name(e)} = {MEANING.get(e, e)}" for e in missing))
