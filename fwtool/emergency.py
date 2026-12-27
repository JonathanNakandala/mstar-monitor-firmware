"""Emergency repair: in the session that did the damage, write this session's own backup back.

Entered when guard.py sees a stray, when the final compare finds a change in a sector that is never
written, or when `resume` / `restore` of an unfinished session finds one. It is the only way a normally
refused sector is written, and then only with flash.Grant: the sectors that differ from the backup, and
for each only the backup's own bytes (an opaque copy). Nothing is computed, signed or checksummed.

The end state is the backup, the one image known to have started. Where the backup itself would not start
(a session opened on a damaged chip) only sectors outside the plan are put back, and `resume` goes on.
"""

from pathlib import Path

import structlog

from . import guard, layout
from .flash import FlashError, Grant
from .journal import Journal

log = structlog.stdlib.get_logger()

ROUNDS = 8  # write rounds before giving up; each sector also has Config.sector_attempts

DO_NOT_POWER_OFF = (
    "DO NOT remove power, press the power button or unplug the monitor: it still runs from memory, and the "
    "flash may not start it again.",
    "Keep this session directory (backup.bin, journal.json). Keep the computer awake.",
    "Reconnect USB if it dropped, then run: fwtool resume --session <this directory> --unit <label> --write",
    "If it fails again, try again, try another USB cable or port, then the video-cable route. "
    "An external programmer writing backup.bin is the last resort.",
)


class RepairStopped(Exception):
    """The chip does not hold the backup."""


def instructions(route: str | None = None) -> None:
    for number, step in enumerate(DO_NOT_POWER_OFF, 1):
        if route:  # without the option, resume of this session is refused for want of E10
            step = step.replace("--write", f"--{route} --write")
        log.error("Emergency", number=number, step=step)


def unrepairable(sector: int) -> bool:
    """Free flash whose top address byte is a chip command: a program there that loses its opcode byte is
    that command (layout.OPCODE_BLOCKS). Nothing reads it, so damage there is left."""
    return sector >> 16 in layout.OPCODE_BLOCKS


def order(sectors: set[int], planned: set[int], backup: bytes) -> list[int]:
    """Boot code and PM banks first, then other strays, then the planned sectors with the boot-checked
    ones last, and unused flash at the very end. Ascending inside each group."""
    from .builder import boot_critical

    critical = set(boot_critical(backup, sorted(planned)))

    heads = layout.calibration_heads(sectors)

    def rank(s: int) -> tuple[int, ...]:
        if s < layout.WRITE_FLOOR:
            return 0, s
        if s >= guard.END:
            return 4, s in heads, s  # a calibration's block after its tables
        if s not in planned:
            return 1, s
        return (3 if s in critical else 2), s

    return sorted(sectors, key=rank)


def damaged(flasher, backup: bytes, end: int, keep: set[int]) -> set[int]:
    """The sectors below `end` that do not hold the backup, confirmed by two further reads."""
    flasher._alive()
    data = flasher._read(0, end)
    check = guard.Guard(flasher._read, backup, alive=flasher._alive)
    found = set()
    for sector in range(0, end, layout.SECTOR):
        span = slice(sector, sector + layout.SECTOR)
        if sector in keep or guard.same(sector, data[span], backup[span]):
            continue
        if unrepairable(sector):
            log.warning("Unused flash differs and is left as it is", address=hex(sector))
        elif check.changed(sector):
            found.add(sector)
    flasher._alive()
    return found


def _check_link(flasher, backup: bytes, sectors: list[int]) -> bool:
    """The link check, judged against what the start of the chip holds now. Where that cannot show a
    shifted byte (an erased or damaged first sector) it is skipped: that sector is what needs writing."""
    from .flasher import Refused

    start = flasher._read(0, layout.PAGE + 33)
    n = layout.PAGE  # check_link sends whole pages, so the answer it expects starts here
    if start[n : n + 32] in (start[n - 1 : n + 31], start[n + 1 : n + 33]):
        log.warning("The start of the chip cannot show a shifted byte, the link cannot be checked")
        return True
    try:
        flasher.check_link(backup, sectors, chip=start)
    except Refused as e:
        log.error("Link check failed", reason=str(e))
        return False
    return True


def repair(flasher, backup: bytes, journal: Journal, session: Path, *, keep: set[int], planned: set[int]) -> int:
    """Write the backup over every sector that differs from it (`keep`: sectors left alone), verify the
    whole chip, and return the number of sector writes. Raises RepairStopped; OSError passes through."""
    from .flasher import WriteFailed

    log.error("EMERGENCY REPAIR: writing this session's backup back. Do NOT remove power")
    # What was being written when a run stopped may read right and be weak: write it whatever it reads.
    owed = set(journal.unsettled) | ({journal.in_progress} - {None} if journal.emergency else set())
    journal.unsettled = sorted(owed)  # before in_progress moves on
    cut = owed - keep
    journal.emergency = not keep
    journal.restoring, journal.complete, journal.done = not keep, False, []
    journal.record("warning", detail="emergency repair from the session backup")
    journal.save(session)
    unknown = {journal.in_progress} - {None}  # left half written: never judged, only written
    queue = damaged(flasher, backup, guard.END, keep) | cut
    written, rounds = 0, 0
    while True:
        flasher.flash.recover()
        if status := flasher.flash.status():
            raise RepairStopped(f"the flash status register reads {status:#04x}: the chip may refuse writes")
        if not queue:
            log.info("Verifying whole chip against the backup")
            queue = damaged(flasher, backup, layout.FLASH_SIZE, keep)
            if not queue:
                break
        rounds += 1
        sectors = order(queue, planned, backup)
        if rounds > ROUNDS:
            raise RepairStopped(f"after {ROUNDS} rounds these still differ: {', '.join(map(hex, sectors[:8]))}")
        log.warning("Sectors to write back", round=rounds, sectors=[hex(s) for s in sectors])
        if not _check_link(flasher, backup, sectors):
            continue
        current = bytearray(backup)
        for s in queue | keep:  # what the chip holds now, for the watch over these writes
            current[s : s + layout.SECTOR] = flasher._read(s, layout.SECTOR)
        flasher.guard = guard.Guard(flasher._read, current, skip=queue | (unknown & keep), alive=flasher._alive)
        flasher.flash.grant = Grant(backup, frozenset(sectors))
        journal.plan = sectors
        try:
            for sector in sectors:
                journal.in_progress = sector
                journal.record("sector_start", sector)
                journal.save(session)
                flasher._write_sector(sector, backup)
                written += 1
                journal.done.append(sector)
                journal.in_progress = None
                if sector in journal.unsettled:
                    journal.unsettled.remove(sector)
                journal.record("done", sector)
                journal.save(session)
            queue = set()
        except (guard.Stray, WriteFailed, FlashError, TimeoutError) as e:
            log.error("Repair interrupted, looking again", reason=str(e))
            journal.record("warning", journal.in_progress, f"repair: {e}")
            journal.save(session)
            half = {journal.in_progress} - {None}
            queue = damaged(flasher, backup, guard.END, keep) | half | (set(journal.unsettled) - keep)
        finally:
            flasher.flash.grant = None
            flasher.guard = None
    journal.in_progress, journal.complete = None, not keep
    journal.record("warning", detail="emergency repair verified")
    journal.save(session)
    log.warning("The chip holds the session backup again and was verified whole", sectors_written=written)
    return written
