"""Make the chip equal a known-good whole image, sector by sector. Used by recover.py.

The order, erase, program, read-back, retry, link check and protections are fwtool's own (see
recover_reuse). recover_guard does the writing, with fwtool's stray guard. The monitor is reset by the caller only after `recover` returns, which it does
only when every byte of the chip has been read and equals the image.
"""

from __future__ import annotations

import json
import os
import types
from pathlib import Path

from . import recover_reuse as reuse
from .. import holes, identity, layout, loader_emu
from ..firmware import Descriptor, ImageError, partitions, sha256
from ..flash import FlashError, id_problem
from .recover_guard import Guarded, Refused, WriteFailed, unrepairable

FAMILY = "dell-up2718q"
BLOCK = 0x10000
ROUNDS = 6
READ_RATE = 4096.0  # bytes per second, measured on this route
SECTOR_SECONDS = 125.0  # erase, program, guard reads (476 KB) and read back (inferred, never run)


_ns: dict = {"layout": layout, "holes": holes, "Descriptor": Descriptor, "FlashError": FlashError, "Refused": Refused,
             "WriteFailed": WriteFailed, "id_problem": id_problem, "log": reuse.PrintLog(), "_PAIRS": [], "_PAIRS_KEPT": 4}
changed_sectors, boot_critical = reuse.lift("fwtool/builder.py",
                                            ("changed_sectors", "boot_critical"), _ns)
forgive_padding, fast_page_ok = reuse.lift("fwtool/flasher.py",
                                           ("forgive_padding", "fast_page_ok"), _ns)
_METHODS = ("_read", "_write_sector", "check_link", "_plan", "_check_module_landing", "_erase", "_alive")
_LIFTED = reuse.lift("fwtool/flasher.py", tuple(f"Flasher.{n}" for n in _METHODS), _ns)


def check_target(target: bytes) -> None:
    """Refused unless `target` is a whole, bootable image of this monitor's family."""
    if len(target) != layout.FLASH_SIZE:
        raise Refused(f"the image is {len(target)} bytes; a whole flash image is {layout.FLASH_SIZE}")
    if reason := holes.image_refusal({"target": target}):
        raise Refused(reason)
    for a, b in holes.BLANKED:
        if target[a:b] == bytes(b - a):
            raise Refused(f"the image is blanked: {a:#x}-{b:#x} is all zero. Use a whole read of the chip")
    registry = identity.Registry()
    try:
        registry.check_family(FAMILY)
        registry.check_engine(FAMILY, layout.POLICY)
        registry.check_images(FAMILY, {"target": target})
        loader_emu.boot(target)
        loader_emu.check_resources(target)
    except (identity.IdentityRefused, loader_emu.WouldNotBoot, ImageError) as error:
        raise Refused(f"the image is not a good image of this monitor: {error}") from error


def check_chip(flash) -> None:
    """The flash is the expected one and nothing in its state would stop an erase or program."""
    flash.recover()  # ends a half-sent command, waits for a running erase, drops write enable
    try:
        identity.Registry().check_chip(FAMILY, flash.identify(), flash.status())
    except identity.IdentityRefused as error:
        raise Refused(str(error)) from error
    security = flash.security_register()
    if security & 0x80:
        raise Refused(f"security register {security:#04x}: WPSEL is set, per-block locks are active. "
                      "This tool does not change them")
    if security & 0x0C:
        raise Refused(f"security register {security:#04x}: an erase or program is suspended. "
                      "Remove mains from the monitor and catch it at startup again")
    if security & 0x60:
        reuse.PrintLog.sink(f"  note: the flash reports an earlier failed erase/program ({security:#04x})")


def regions(target: bytes) -> list[tuple[str, int, int]]:
    """(name, start, end), in the order they are read: what stops the boot first."""
    desc = Descriptor.at(target, layout.DESCRIPTOR)
    low = desc.prefix - desc.prefix % BLOCK
    high = desc.end + -desc.end % BLOCK
    used = max(p.address + p.length for p in partitions(target).values())
    used = max(used, layout.TRAILER_CRC_AT + 4)
    used += -used % BLOCK
    return [("boot-checked (application)", low, high), ("loader and descriptor", 0, low),
            ("menus and data", high, used), ("the rest of the chip", used, layout.FLASH_SIZE)]


class State:
    """What a run has done, so that the next one continues. Advisory: the chip is what counts."""

    def __init__(self, path: Path | None, target: bytes) -> None:
        self.path, self.digest = path, sha256(target)
        self.plan: list[int] = []
        self.verified: set[int] = set()
        self.baseline = False  # our writes began on a chip whose refused sectors equalled the image
        # Sectors being written and not yet read back. A later run writes them again whatever they read:
        # an interrupted erase or program can leave cells that read right only once.
        self.writing: list[int] = []
        if path is None or not path.exists():
            return
        try:
            saved = json.loads(path.read_text())
            if saved["target"] != self.digest:
                raise Refused(f"{path} belongs to another image: use the same image as before")
            self.plan = [int(s) for s in saved["plan"]]
            self.verified = {int(b) for b in saved["verified"]}
            self.baseline = saved.get("baseline") is True
            self.writing = [int(s) for s in saved.get("writing", [])]
        except (ValueError, KeyError, TypeError) as error:
            raise Refused(f"{path} is damaged ({error}): move it away; nothing is lost") from error

    def save(self) -> None:
        if self.path is None:
            return
        temporary = self.path.with_name(self.path.name + ".tmp")
        with open(temporary, "w") as f:
            json.dump({"target": self.digest, "plan": self.plan, "verified": sorted(self.verified),
                       "baseline": self.baseline, "writing": self.writing}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, self.path)


class Recovery(Guarded):
    _read, _write_sector, check_link, _plan, _check_module_landing, _erase, _alive = _LIFTED

    def __init__(self, flash, target: bytes, state: State, log=None, *, link_frames: int = 1000) -> None:
        self.flash, self.target, self.state = flash, target, state
        self.say = log or reuse.PrintLog.sink
        self.config = types.SimpleNamespace(read_chunk=BLOCK, read_retries=3, sector_attempts=3,
                                            link_frames=link_frames, fast_pages=False,
                                            locked_span=False, family=FAMILY)
        self.registry = identity.Registry()
        # What the chip holds where it was read; elsewhere the image, so that it shows no difference.
        self.chip = bytearray(target)

    def _note(self, kind: str, sector: int, detail: str) -> None:
        self.say(f"  {kind} of sector {sector:#x}: {detail}")

    # -- reading ------------------------------------------------------------------------------

    def differing(self, sectors) -> list[int]:
        seen = forgive_padding(bytes(self.chip), self.target)
        size = layout.SECTOR
        return [s for s in sectors if seen[s : s + size] != self.target[s : s + size]]

    def read_sectors(self, sectors) -> list[int]:
        """Read these sectors and return those that differ. A difference is read twice."""
        for sector in sectors:
            self.chip[sector : sector + layout.SECTOR] = self._read(sector, layout.SECTOR)
        wrong = self.differing(sectors)
        for sector in wrong:
            self.chip[sector : sector + layout.SECTOR] = self._read(sector, layout.SECTOR)
        return self.differing(wrong)

    def scan(self, names: list[tuple[str, int, int]], *, first: bool = False) -> list[int]:
        """Read the blocks of these regions not yet verified. Returns the sectors that differ. With
        `first`, stops after the first region that has any, to repair it before reading on."""
        found: list[int] = []
        for name, start, end in names:
            blocks = [b for b in range(start, end, BLOCK) if b not in self.state.verified]
            if not blocks:
                continue
            minutes = len(blocks) * BLOCK / READ_RATE / 60
            self.say(f"Reading {name}, {start:#x}-{end:#x}: about {minutes:.0f} min")
            here: list[int] = []
            for number, block in enumerate(blocks, 1):
                wrong = self.read_sectors(range(block, block + BLOCK, layout.SECTOR))
                if wrong:
                    self.say(f"  differs: {', '.join(f'{s:#x}' for s in wrong)}")
                    here += wrong
                else:
                    self.state.verified.add(block)
                    self.state.save()
                if number % 8 == 0:
                    left = (len(blocks) - number) * BLOCK / READ_RATE / 60
                    self.say(f"  {number}/{len(blocks)} blocks, about {left:.0f} min left")
            self.say(f"  {name}: {len(here)} sectors differ")
            found += here
            if first and found:
                break
        return found

    # -- planning -----------------------------------------------------------------------------

    def plan(self, sectors: list[int]) -> list[int]:
        """fwtool's order and refusals for these differing sectors. Refused sectors that changed during
        our own writes (`restorable`) come first; any other refused difference stops."""
        back = sorted(s for s in sectors if self.restorable(s))
        sectors = [s for s in sectors if s not in back]
        if bad := unrepairable(sectors):
            raise Refused("the chip differs from the image where nothing may be written over a cable:\n  "
                          + "\n  ".join(bad[:12])
                          + "\nEither this is the wrong image, or only an external programmer can repair it")
        only = bytearray(self.target)
        for s in sectors:
            only[s : s + layout.SECTOR] = self.chip[s : s + layout.SECTOR]
        return back + self._plan(bytes(only), self.target, True, (), force=set(sectors) & set(self.state.writing))

    def show(self, plan: list[int]) -> None:
        critical = set(boot_critical(self.target, plan))
        self.say(f"Sector plan: {len(plan)} sectors of 4 KB, in this order")
        for number, sector in enumerate(plan, 1):
            self.say(f"  {number:4}  {sector:#08x}" + ("  boot-checked" if sector in critical else "")
                     + ("  normally refused: changed during this tool's writes" if self.restorable(sector) else ""))
        write = len(plan) * SECTOR_SECONDS / 60
        verify = layout.FLASH_SIZE / READ_RATE / 60
        self.say(f"Estimate: writing {write:.0f} min, then reading the whole chip {verify:.0f} min")

    # -- writing (write() is in recover_guard) ------------------------------

    def check_chip(self) -> None:
        check_chip(self.flash)

    def owe(self, journal: Path) -> None:
        """Take from a fwtool session's journal.json the sectors it was writing when it stopped."""
        try:
            saved = json.loads(journal.read_text())
            images = (saved["backup_sha256"], saved["target_sha256"])
            done = saved["complete"] is True
            owed = {saved["in_progress"], *saved.get("unsettled", [])} - {None}
            owed = sorted(int(s) for s in owed)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Refused(f"{journal} cannot be used: {error}") from error
        if self.state.digest not in images and saved.get("route") == "no-programmer":
            # A later ladder stage: stock is in neither image. What it names is rewritten with stock anyway.
            self.say(f"{journal}: a ladder stage's session; its images are not this one")
        elif self.state.digest not in images:
            raise Refused(f"{journal} is from a session with neither of its images equal to this one")
        if done or not owed:
            self.say(f"{journal}: no sector was left being written")
            return
        for sector in owed:
            if not 0 <= sector < layout.FLASH_SIZE or sector % layout.SECTOR:
                raise Refused(f"{journal} names {sector:#x}, which is not a sector")
            if unrepairable([sector]) and not self.restorable(sector):
                self.say(f"WARNING: {journal} says {sector:#08x} was being written. It is normally refused, so it "
                         "is written only as usual, not merely for that")
            elif sector not in self.state.writing:
                self.say(f"{sector:#08x} was being written per {journal}: it is written again whatever it reads")
                self.state.writing.append(sector)

    def look(self, *, hint: tuple[int, ...] = ()) -> list[int] | None:
        """Read only. The sector plan, [] when the whole chip matches, None when everything read so
        far matches but that is not the whole chip."""
        check_chip(self.flash)
        order = regions(self.target)
        known = sorted({*self.state.plan, *self.state.writing, *hint})
        found = set(self.read_sectors(known)) if known else set()
        found.update(self.scan(order[:3]))
        found.update(self.state.writing)
        if found:
            plan = self.plan(sorted(found))
            self.show(plan)
            return plan
        return [] if self._complete(order) else None

    def run(self, *, hint: tuple[int, ...] = ()) -> None:
        """Write what differs until the whole chip has been read and equals the image."""
        check_chip(self.flash)
        order = regions(self.target)
        found: list[int] = []
        if known := sorted({*self.state.plan, *self.state.writing, *hint}):
            self.say(f"Reading the {len(known)} sectors already known to be in question")
            found = self.read_sectors(known)
        # All that the guard watches is read before the first erase: a later difference is then a stray.
        found = sorted({*found, *self.scan(order[:3]), *self.state.writing})
        for round_number in range(ROUNDS + 1):
            if found:
                if round_number == ROUNDS:
                    raise WriteFailed(f"the chip still differs after {ROUNDS} rounds of writing")
                plan = self.plan(found)
                self.show(plan)
                self.write(plan)
            self.say("Checking the whole chip")
            found = self.scan(order, first=True)
            if not found:
                break
        if status := self.flash.status():
            raise WriteFailed(f"the flash status register reads {status:#04x}, expected 0x00")
        if found or not self._complete(order):
            raise WriteFailed("part of the chip has not been read back as equal")
        self.state.plan, self.state.baseline = [], False
        self.state.save()

    def _complete(self, order) -> bool:
        return all(b in self.state.verified for _, start, end in order for b in range(start, end, BLOCK))
