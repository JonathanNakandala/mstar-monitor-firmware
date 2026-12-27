"""The writing half of recover_core.Recovery, watched by fwtool's stray guard.

After each erase, and after each sector's page programs, fwtool.guard.Guard reads the places one wrong
byte could have put them (guard.py has the list). A sector found changed is written again from the image before anything
else. A sector that is normally refused (boot code, PM code, 0109, the trailer) is written only under
fwtool's flash.Grant: that sector alone, only the image's own bytes, and only when `state.baseline`
says that every watched sector of this kind equalled the image before this tool's first erase, so
the difference arose during its writes. A chip that differed there before is refused, as always.
"""

from __future__ import annotations

from . import recover_reuse  # noqa: F401  (the structlog stand-in; must come first)
from .. import guard, holes, layout
from ..flash import Grant

STRAYS = 40  # sectors found changed in one plan before giving up; one 64 KB erase is 16


class Refused(Exception):
    """A precondition failed. Nothing further is erased or programmed."""


class WriteFailed(Exception):
    """The chip does not hold the image."""


def unrepairable(sectors) -> list[str]:
    """The sectors among these that an ordinary write refuses, with the reason."""
    out = []
    for sector in sectors:
        reason = holes.sector_refusal([sector]) or layout.protected_reason(sector)
        if reason:
            out.append(f"{sector:#08x}: {reason}")
    return out


class Guarded:
    guard: guard.Guard | None = None  # watches the writes in progress; used by _write_sector

    def restorable(self, sector: int) -> bool:
        """A normally refused sector that may be written back: it changed during our own writes."""
        return self.state.baseline and sector < guard.END and bool(unrepairable([sector]))

    def _watch(self, queue: list[int]) -> None:
        self.guard = guard.Guard(self._read, self.chip, skip=queue, alive=self._alive)

    def _link(self, queue: list[int]) -> None:
        """fwtool's link check. After a stray in the loader the start of the chip is not the image's:
        judge by what it holds, and skip where that cannot show a shifted byte (emergency.py does)."""
        if not any(self.restorable(s) for s in queue):
            self.check_link(self.target, queue)
            return
        n = layout.PAGE
        start = self._read(0, n + 33)
        if start[n : n + 32] in (start[n - 1 : n + 31], start[n + 1 : n + 33]):
            self.say("The start of the chip cannot show a shifted byte: the link cannot be checked")
            return
        self.check_link(self.target, queue, chip=start)

    def write(self, plan: list[int]) -> None:
        if not plan:
            return
        if reason := holes.sector_refusal([s for s in plan if not self.restorable(s)]):
            raise Refused(reason)
        self.check_chip()
        self._link(plan)  # before the first erase
        self.state.plan, self.state.verified = list(plan), set()  # any write can have gone astray
        self.state.baseline = True  # run() has read all that is watched; refused sectors were equal
        self.state.save()
        queue, strays = list(plan), 0
        self._watch(queue)
        while queue:
            sector = queue[0]
            if sector == layout.MODULE_AREA:
                self._check_module_landing(sector)
            self.say(f"Writing sector {sector:#08x} ({len(queue)} left)")
            if sector not in self.state.writing:  # on disk before the erase: a cut run writes it again
                self.state.writing.append(sector)
                self.state.save()
            if self.restorable(sector):
                self.say("  normally refused; written back with the image's own bytes")
                self.flash.grant = Grant(self.target, frozenset({sector}))
            try:
                self._write_sector(sector, self.target, None)
            except guard.Stray as stray:
                strays += 1
                self.say(f"STRAY WRITE: sector {stray.sector:#08x} changed. Do NOT remove power. "
                         "Writing it back first")
                queue = [stray.sector, *(s for s in queue if s != stray.sector)]
                self.state.plan = list(queue)
                self.state.save()
                if strays > STRAYS:
                    raise WriteFailed(f"{strays} stray writes: the link or the chip is not to be trusted") from stray
                self.flash.recover()
                self._watch(queue)
                continue
            finally:
                self.flash.grant = None
            queue.pop(0)
            self.state.writing.remove(sector)
            self.chip[sector : sector + layout.SECTOR] = self.target[sector : sector + layout.SECTOR]
            self.state.plan = list(queue)
            self.state.save()
        self.guard = None
