"""Bring the chip to a target image, one 4 KB sector at a time.

A session directory holds backup.bin (the chip before the first erase), target.bin and
journal.json. The monitor is reset only after every byte of the chip has been read back and
matched. After any failure it is left running as it is: do not power it off.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path

import structlog
from pydantic import BaseModel, ConfigDict, Field

from . import calstore, emergency, firmware, gate, holes, identity, inputs, ladder, layout, ledger, loader_emu, noprog, power, protected_guard, slots, steps
from .builder import boot_critical, changed_sectors
from .firmware import ImageError, le32, sha256
from .flash import Flash, FlashError, id_problem
from .guard import Guard, Stray, other_monitor
from .journal import TOOL_VERSION, Journal, JournalError, refuse_repo_session, write_durably
from .report import Review

log = structlog.stdlib.get_logger()


class Refused(Exception):
    """A precondition failed. Nothing was erased or programmed."""


class WriteFailed(Exception):
    """The chip does not hold the target. Do NOT reset or power off the monitor."""


class ChangedElsewhere(WriteFailed, Stray):
    """The final compare found a change in a sector that is never written."""


class Repaired(WriteFailed):
    """A stray write stopped this run. The chip holds the session backup again, verified whole."""


class Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sector_attempts: int = Field(default=3, ge=1, le=10)
    read_chunk: int = Field(default=0x10000, ge=256, le=0x10000)  # 64 KB used by dump_flash.py
    read_retries: int = Field(default=3, ge=1)
    link_frames: int = Field(default=1000, ge=0)  # 0 skips the link check
    guard: bool = True  # after each erase and written sector, look for a stray write (guard.py); tests only turn it off
    # Opt in to one command per page where fast_page_ok shows that no lost or repeated byte can do
    # harm. Off by default: slower, and the proof is in tests/test_fast_pages.py.
    fast_pages: bool = False
    # Enforce the locked-span and commit-last classes of the layout policy (the trailer sector is then
    # writable, its locked spans carried from the chip, and it is written last). Off by default.
    locked_span: bool = False
    # The family the user says this chip and these images belong to (identity.py). Its profile and layout policy decide
    # whether any write is allowed at all; an unknown or L0-only family refuses before the first chip command.
    family: str = "dell-up2718q"
    # The unit's label in the capability ledger. Required for every real (not simulated) write.
    unit: str | None = None


NEXT_STEPS = (
    "Do not reset the monitor from this tool. The chip was read back whole and holds the target.",
    f"{power.UNPLUG}. Not earlier than now.",
    "Then look at the picture, open the menu and change the input. `fwtool status` reads what is installed.",
    "If the monitor does not start: keep the session directory (backup.bin, journal.json) and read docs/recovery.md.",
)


@dataclass
class PostVerify:
    """What the final whole-chip read-back showed, before anything resets the monitor."""

    readback_sha256: str
    wanted_sha256: str
    exact: bool  # the raw read-back equals the wanted image byte for byte
    padding_pages_forgiven: int  # erased-padding pages damaged by a corrupted command, not repairable
    boot_slot: str  # which slot the loader emulation boots on the read-back
    resources_checked: bool  # partition CRC-16s, streams and trailer CRC-32 checked on the read-back
    steps: tuple[str, ...] = field(default=NEXT_STEPS)


def forgive_padding(actual: bytes, wanted: bytes) -> bytes:
    """`actual`, with damage to the erased padding taken back. A repeated 02 byte programs a page of
    layout.PADDING_START-PADDING_END, which cannot be repaired over ISP (below the write floor) and
    needs no repair. Only pages where `actual` has bits cleared that `wanted` has set are forgiven:
    nothing else can be programmed there, so anything else is real and is left to be reported."""
    out = None
    for at in range(layout.PADDING_START, layout.PADDING_END, layout.PAGE):
        page = slice(at, at + layout.PAGE)
        if actual[page] != wanted[page] and all(a & w == a for a, w in zip(actual[page], wanted[page])):
            log.warning("Unused padding was written to by a corrupted command", address=hex(at))
            out = out or bytearray(actual)
            out[page] = wanted[page]
    return actual if out is None else bytes(out)


forgive_spill = forgive_padding  # the earlier name


def fast_page_ok(address: int, page: bytes, current: bytes, wanted: bytes) -> bool:
    """May `page` (256 bytes for `address`) be sent as one command? Only where layout allows a full
    page at that address and page 0 of block a1, where a lost a2 byte would put the data, is all
    zero in the chip as read and in the image to be written: programming changes no bit of zeros, and
    a page that is zero in both is never written by this run, so it stays zero. Same-block and
    padding landings are covered as for single bytes."""
    if layout.full_page_refusal(address, len(page.rstrip(b"\xff"))):
        return False
    landing = layout.landing_page(address)
    zero = bytes(layout.PAGE)
    return current[landing : landing + layout.PAGE] == zero == wanted[landing : landing + layout.PAGE]


class Flasher:
    def __init__(self, flash: Flash, config: Config | None = None,
                 registry: identity.Registry | None = None, ledger_dir: Path | None = None,
                 no_programmer: noprog.Route | None = None) -> None:
        self.flash = flash
        self.route = no_programmer  # noprog.py; None: every boot-checked write needs E10
        self._ledger_dir = ledger_dir
        self._ledger: tuple[ledger.Ledger, str | None] | None = None  # loaded on first use, never written here
        self.config = config or Config()
        self.registry = registry or identity.Registry()
        self._journal: tuple[Journal, Path] | None = None  # the session being written, for events
        self.post_verify: PostVerify | None = None  # set by the last successful whole-chip verify
        self.guard: Guard | None = None  # watches the writes in progress
        if hasattr(flash, "locked_span"):
            flash.locked_span = self.config.locked_span

    # -- the record file: consulted, never written here; `fwtool record` appends ------------

    def ledger_state(self) -> tuple[ledger.Ledger, str | None]:
        """(ledger, reason): any ledger problem gives an empty ledger plus the reason, so a bad ledger means no records."""
        if self._ledger is None:
            self._ledger = ledger.load_or_empty(self._ledger_dir, label=self.config.unit)
        return self._ledger

    def require_ledger_record(self, label: str, experiment: str, session_sha256: str | None = None) -> None:
        """Refused unless the ledger holds a passing record of `experiment` for unit `label` (and, when given, for that session)."""
        led, reason = self.ledger_state()
        if not gate.passed(led.records_for(label), experiment, session_sha256):
            raise Refused(f"records: no record of {steps.name(experiment)}" + (f" ({reason})" if reason else ""))

    def _gate(self, sectors: list[int], before: bytes, after: bytes, commit_sectors: tuple[int, ...],
              needs: tuple[str, ...] | None = None, *, rollback: bool = False,
              waiver: tuple[bytes, bytes] | None = None, restoring: bool = False) -> None:
        """The default ledger gate: nothing that is not a simulated chip is written without its records.

        `waiver`: (what is there, what is written), which the no-programmer route judges to drop E10.
        It is (before, after) unless given; `restoring` never waives a write that adds the clamp."""
        if self._simulated():
            return
        commit = bool(set(commit_sectors) & set(sectors))
        try:
            rollback = rollback or gate.is_original(self.config.unit, after, self._ledger_dir)
            needs = needs or gate.required(sectors, before, after, commit=commit, rollback=rollback)
            if self.route and not commit and gate.RECOVERY in needs:
                pair = waiver or (before, after)
                e0 = noprog.e0_sha256(self.config.unit, self._ledger_dir)
                if (noprog.undoes_stage(sectors, *pair, e0) if restoring else noprog.judge(sectors, *pair, e0)):
                    needs = tuple(n for n in needs if n != gate.RECOVERY)
            gate.check(self.config.unit, needs, family=self.config.family,
                       chip=self.registry.profiles[self.config.family]["chip"], directory=self._ledger_dir)
        except gate.GateError as e:
            raise Refused(str(e)) from e

    def _check_route(self) -> None:
        if self.route and not self.config.guard:
            raise Refused("no-programmer route: the stray-write guard cannot be turned off")

    def _check_stage_write(self, base: bytes, target: bytes) -> None:
        """noprog.check_forward and the options a new stage write on this route may not use."""
        off = [name for name, bad in (("the link check", not self.config.link_frames),
                                      ("halting the cores", not getattr(self.flash, "halt_cores", True)),
                                      ("one byte per command (--fast-pages)", self.config.fast_pages),
                                      ("the locked trailer (--locked-span)", self.config.locked_span)) if bad]
        if off:
            raise Refused("no-programmer route: a new stage write keeps " + ", ".join(off))
        try:
            noprog.check_forward(self.route, base, target, unit=self.config.unit, real=not self._simulated(),
                                 directory=self._ledger_dir)
        except noprog.NotAccepted as e:
            raise Refused(str(e)) from e

    @contextmanager
    def _route_log(self, journal: Journal, session: Path, wanted: bytes, *, new: bool,
                   back: bool) -> Iterator[None]:
        if not self.route or self._simulated():
            yield
            return
        try:
            with noprog.logged(self.config.unit, journal, session, wanted, new=new, back=back,
                               directory=self._ledger_dir, repaired=Repaired):
                yield
        except noprog.NotAccepted as e:
            raise Refused(str(e)) from e

    def _refuse_holed(self, **images: bytes) -> None:
        """Before any chip command: a holed image (holes.py) never stands for what a real chip holds."""
        if not self._simulated() and (reason := holes.image_refusal(images)):
            raise Refused(reason)

    @contextmanager
    def _locked_spans(self) -> Iterator[None]:
        """Config.locked_span on for one identity rewrite (or its repair): the trailer sector is writable then."""
        before = self.config
        self.config = before.model_copy(update={"locked_span": True})
        if hasattr(self.flash, "locked_span"):
            self.flash.locked_span = True
        try:
            yield
        finally:
            self.config = before
            if hasattr(self.flash, "locked_span"):
                self.flash.locked_span = before.locked_span

    # -- reading ----------------------------------------------------------------------------

    def _read(self, address: int, length: int) -> bytes:
        out = bytearray()
        while len(out) < length:
            step = min(self.config.read_chunk, length - len(out))
            for attempt in range(1, self.config.read_retries + 1):
                try:
                    out += self.flash.read(address + len(out), step)
                    break
                except (TimeoutError, FlashError) as e:
                    log.warning("Read failed", address=address + len(out), attempt=attempt,
                                reason=str(e))
                    if attempt == self.config.read_retries:
                        raise
        return bytes(out)

    def read_chip_twice(self, unstable_allowed: frozenset[int] = frozenset()) -> bytes:
        """`unstable_allowed`: sectors an interrupted write was working on. A half-erased sector
        can read differently each time; it is rewritten anyway."""
        passes = []
        for number in (1, 2):
            log.info("Reading whole chip", read_pass=number)
            passes.append(self._read(0, layout.FLASH_SIZE))
        unstable = set(changed_sectors(passes[0], passes[1]))
        if unstable - unstable_allowed:
            raise Refused(f"two reads of the chip differ in {len(unstable)} sectors")
        if unstable:
            log.warning("Sectors read unstably", sectors=[hex(s) for s in sorted(unstable)])
        return passes[0]

    def _check_family(self, **images: bytes) -> None:
        """The monitor check before any chip command: allowlist, levels, chip record, engine policy, and what each image looks like."""
        for name, image in images.items():
            if reason := inputs.elf_problem(f"the {name}", image):
                raise Refused(reason)
        try:
            self.registry.check_family(self.config.family)
            self.registry.check_engine(self.config.family, layout.POLICY)
            self.registry.check_images(self.config.family, images)
        except identity.IdentityRefused as e:
            raise Refused(str(e)) from e

    def _check_chip(self) -> None:
        self.flash.recover()
        try:
            self.registry.check_chip(self.config.family, self.flash.identify(), self.flash.status())
        except identity.IdentityRefused as e:
            raise Refused(str(e)) from e

    def _alive(self) -> None:
        """Raise unless the chip is idle and answers with its id: a busy chip, or a bridge that left ISP,
        reads 00 or FF everywhere, which would look like damage."""
        self.flash.recover()
        identity = self.flash.identify()
        if identity.hex() != self.registry.profiles[self.config.family]["chip"]["jedec"].lower():
            raise FlashError(id_problem(identity))

    def check_link(self, wanted: bytes, sectors: list[int], *, chip: bytes | None = None) -> None:
        """Send the pages about to be programmed inside harmless read commands, and check that
        each arrived with the right length. It measures the link; it cannot vouch for the next
        frame. `wanted` supplies the expected bytes at the start of the chip, or `chip` where they
        may differ (a repair)."""
        pages = [page for sector in sectors for at in range(sector, sector + layout.SECTOR,
                 layout.PAGE) if (page := wanted[at : at + layout.PAGE]) != b"\xff" * layout.PAGE]
        if not pages or not self.config.link_frames:
            return
        log.info("Checking the link to the chip", frames=self.config.link_frames)
        for number in range(self.config.link_frames):
            filler = pages[number % len(pages)]
            n, length = len(filler), 32
            start = wanted if chip is None else chip
            expected = start[n : n + length]
            if expected in (start[n - 1 : n - 1 + length], start[n + 1 : n + 1 + length]):
                raise Refused("link check: the start of the chip cannot show a shifted byte")
            for attempt in range(1, self.config.read_retries + 1):
                try:
                    got = self.flash.read_after(filler, length)
                    break
                except TimeoutError:  # a lost USB report, not a wrong byte
                    if attempt == self.config.read_retries:
                        raise
                    self.flash.recover()
                except FlashError as e:
                    raise Refused(f"link check failed at frame {number + 1}: {e}") from e
            if got != expected:
                raise Refused(f"link check failed at frame {number + 1}: bytes are lost or "
                              "repeated on the way to the chip")

    # -- entry points -----------------------------------------------------------------------

    def apply(self, target: bytes, base: bytes, session: Path, *,
              allow_boot_critical: bool = False, commit_sectors: tuple[int, ...] = (),
              review: Review | None = None, ledger_gate: tuple[str, str] | None = None) -> int:
        """Write `target`, which was built from `base`. Returns the number of sectors written.

        `review`: the reviewed preflight report (and optional build and verifier reports). When given, it
        must name exactly these images and agree with the plan computed here, sector by sector, before
        the first erase; otherwise Refused. Its hashes go into the journal.

        On a real chip the ledger must hold the records gate.required names for Config.unit, both for the
        images given (before any chip command) and for the plan computed from the chip (before the first
        erase). `ledger_gate`: one more (unit label, experiment id) that must have passed.

        Repair of a damaged chip: `target` is `base`, the chip differs, and the report therefore says
        'no-change'. The plan is then accepted without the report's sector list, but only with
        `allow_boot_critical` (so a rehearsal never writes), no `commit_sectors`, and an image that is byte
        for byte the chip as the unit's latest E0 read it (gate.is_original: content, never a name). Every
        other guard on the plan (holes, refuse ranges, ledger records) is the same as for any write."""
        self._check_family(base=base, target=target)
        self._refuse_holed(base=base, target=target)
        self._check_route()
        if self.route and commit_sectors:
            raise Refused("no-programmer route: no second slot")
        session = self._new_session(session)
        # Second guard, independent of the build: hdcp ranges never change, dangerous ones only via an approved build.
        if problems := protected_guard.check(base, target, app_content=lambda img: firmware.app_stream(img).data):
            raise Refused("; ".join(problems))
        if ledger_gate is not None:
            self.require_ledger_record(*ledger_gate)
        try:
            loader_emu.boot(target)
            loader_emu.check_resources(target)
        except (loader_emu.WouldNotBoot, ImageError) as e:
            raise Refused(f"the target fails the loader emulation: {e}") from e
        if reason := slots.slot_module_conflict(target):
            raise Refused(reason)
        for sector in changed_sectors(base, target):
            if sector == layout.SIM_MODULE_AREA and self._simulated():
                continue
            if layout.NO_NEW_DATA[0] <= sector < layout.NO_NEW_DATA[1]:
                raise Refused(f"the target changes {sector:#x}: no data is written between "
                              f"{layout.NO_NEW_DATA[0]:#x} and {layout.NO_NEW_DATA[1]:#x}, where a "
                              "repeated or lost byte can reach boot code")
        if review is not None and (bad := review.check_images(base, target)):
            raise Refused("the reviewed report does not hold: " + "; ".join(bad))
        self._check_calibration(base, target)
        self._gate(list(changed_sectors(base, target)), base, target, commit_sectors)
        # On the route, anything but the chip as E0 read it is a new stage write, with all of its requirements.
        # A simulated chip has no E0: there a stage undone (its image as base) counts as putting back.
        e0 = noprog.e0_sha256(self.config.unit, self._ledger_dir) if self.route and not self._simulated() else None
        forward = bool(self.route) and base != target and not (
            sha256(target) == e0 or (self._simulated() and ladder.identify(target, base) is not None
                                     and ladder.identify(base, target) is None))
        if forward:
            self._check_stage_write(base, target)
        self.flash.prepare_write()
        self._check_chip()
        current = self.read_chip_twice()
        boots, boot_note = True, "the chip image boots in the loader emulation"
        try:
            loader_emu.boot(current)
        except (loader_emu.WouldNotBoot, ImageError) as e:
            boots, boot_note = False, str(e)
            log.warning("Chip does not hold a bootable image, restore will not return to it",
                        reason=str(e))
        chip = current
        current = forgive_padding(current, base)
        if forward and current != base:
            raise Refused("no-programmer route: the chip differs from --base. After an interrupted "
                          "write run resume or restore with its session")
        for sector in changed_sectors(base, current):
            if reason := layout.write_class(sector, current, base, locked_span=self.config.locked_span).reason:
                raise Refused(f"the chip differs from the build base at {sector:#x}: {reason}. If an earlier "
                              "write was interrupted, run resume with its session")
        plan = self._plan(current, target, allow_boot_critical, commit_sectors,
                          locked_span=self.config.locked_span)
        classes = self._classes(plan, current, target)
        self._check_calibration(current, target)
        self._gate(plan, current, target, commit_sectors)
        # What the chip holds decides, not the images given (base == target over a chip that differs).
        if self.route and plan and noprog.judge(plan, current, target, e0) not in (
                tuple(ladder.BY_NAME) if forward else
                ("recovery", "removal") if self._simulated() else ("recovery",)):
            raise Refused("no-programmer route: from what the chip holds this write is neither a ladder stage with "
                          "all of its checks nor a return to the chip as it was first read")
        if (le32(current, layout.DESCRIPTOR + 0x18) == slots.SLOT_DESCRIPTOR
                and (live := [hex(s) for s in slots.LIVE_SECTORS if s in plan])):
            log.warning("The slot is armed and these sectors are rewritten: a power cut there can stop the loader",
                        sectors=live)
        if review is not None:
            critical = set(boot_critical(current, plan))
            identical = base == target and not commit_sectors
            repair = (identical and allow_boot_critical
                      and gate.is_original(self.config.unit, target, self._ledger_dir))
            if bad := review.check_plan(plan, {s: classes[hex(s)] for s in plan}, critical,
                                        ordered=not commit_sectors, repair=repair):
                if identical and plan:
                    bad.append("a damaged chip is repaired only with --boot-critical, and only to the chip "
                               "as this unit's latest two reads found it")
                raise Refused("the reviewed report disagrees with fwtool's own plan: " + "; ".join(bad))
            if repair and plan:
                log.warning("Repair: the chip differs from its first backup and is written back to it",
                            sectors=[hex(s) for s in plan], boot_checked=len(critical))
            log.info("Reviewed report matches fwtool's own plan", plan_id=review.preflight.get("plan_id"),
                     sectors=len(plan))
        journal = self._start_session(session, chip, target, plan, classes, review, boots, boot_note)
        with self._route_log(journal, session, target, new=forward, back=not forward):
            return self._converge(current, target, journal, session, commit_sectors)

    def _check_calibration(self, before: bytes, after: bytes) -> None:
        """The calibration area takes a whole calibration or an erased copy, one copy at a time and nothing with it
        (ladder.calibration_problem), on whatever route. Putting back the chip as E0 read it is always open; on a
        simulated chip, which has no E0, taking such a write back is."""
        if not (reason := ladder.calibration_problem(before, after)):
            return
        if gate.is_original(self.config.unit, after, self._ledger_dir) or (
                self._simulated() and ladder.calibration_problem(after, before) is None):
            return
        raise Refused(f"calibration area: {reason}")

    def rewrite_trailer(self, base: bytes, session: Path, *, review: Review | None = None) -> int:
        """Experiment E5: erase the trailer sector and program it with the bytes it already holds.

        The chip must hold `base` byte for byte (erased padding aside), so nothing can change content.
        On a real chip the ledger must hold gate.REWRITE_NEEDS. `review` is the preflight report of
        `base` against itself. Journal, backup, resume and restore are those of any write."""
        sector = gate.TRAILER_SECTOR
        self._check_family(base=base)
        self._refuse_holed(base=base)
        session = self._new_session(session)
        try:
            loader_emu.boot(base)
            loader_emu.check_resources(base)
        except (loader_emu.WouldNotBoot, ImageError) as e:
            raise Refused(f"the base fails the loader emulation: {e}") from e
        if review is not None and (bad := review.check_images(base, base)):
            raise Refused("the reviewed report does not hold: " + "; ".join(bad))
        self._gate([sector], base, base, (), needs=gate.REWRITE_NEEDS)
        with self._locked_spans():
            self.flash.prepare_write()
            self._check_chip()
            chip = self.read_chip_twice()
            current = forgive_padding(chip, base)
            if current != base:
                differ = ", ".join(hex(s) for s in changed_sectors(base, current)[:8])
                raise Refused(f"the chip differs from the base at {differ}: an identity rewrite writes only "
                              "what the chip already holds")
            if review is not None and (bad := review.check_plan([], {}, set())):
                raise Refused("the reviewed report disagrees: " + "; ".join(bad))
            journal = self._start_session(session, chip, base, [sector], self._classes([sector], current, base),
                                          review, True, "the chip image boots in the loader emulation", [sector])
            return self._converge(current, base, journal, session, ())

    def _new_session(self, session: Path) -> Path:
        try:
            session = refuse_repo_session(session)
        except JournalError as e:
            raise Refused(str(e)) from e
        if (session / "journal.json").exists() or (session / "backup.bin").exists():
            raise Refused("this session directory is used: resume, restore, or take a new one")
        return session

    def _start_session(self, session: Path, chip: bytes, target: bytes, plan: list[int], classes: dict[str, str],
                       review: Review | None, boots: bool, boot_note: str,
                       rewrite: list[int] | None = None) -> Journal:
        """Backup, target and journal on disk, before the first erase."""
        session.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_durably(session / "backup.bin", chip)
        write_durably(session / "target.bin", target)
        if sha256((session / "backup.bin").read_bytes()) != sha256(chip):
            raise Refused("the saved backup does not read back")
        journal = Journal(backup_sha256=sha256(chip), target_sha256=sha256(target), plan=plan,
                          classes=classes, tool_version=TOOL_VERSION, chip={"jedec": self.registry.profiles[self.config.family]["chip"]["jedec"]},
                          backup_check={"reread_matches": True, "boots": boots, "detail": boot_note},
                          family=self.config.family, unit=self.config.unit, simulated=self._simulated(),
                          rewrite=rewrite or [], route=noprog.ROUTE if self.route else None,
                          **(review.journal_fields() if review else {}))
        if not boots:
            journal.record("warning", detail="backup does not boot: " + boot_note)
        journal.save(session)
        return journal

    def resume(self, session: Path, *, commit_sectors: tuple[int, ...] = ()) -> int:
        journal, backup, target = self._open_session(session)
        if journal.emergency and journal.complete:  # never "success" for a target that was not written
            raise Refused("a stray write ended this session: the chip was put back to its backup and the target "
                          "was not written. Start a new session to try again")
        if journal.restoring and not journal.emergency:  # the interrupted write was a restore: finishing it is not writing the target again
            log.warning("This session was being restored: continuing to the backup", session=str(session))
            return self.restore(session)
        if reason := slots.slot_module_conflict(target):
            raise Refused(reason)
        return self._finish(journal, backup, target, target, session, commit_sectors)

    def restore(self, session: Path) -> int:
        """Return the chip to the session's backup."""
        journal, backup, target = self._open_session(session)
        try:
            loader_emu.boot(backup)
        except (loader_emu.WouldNotBoot, ImageError) as e:
            raise Refused(f"the session backup would not boot: {e}") from e
        return self._finish(journal, backup, target, backup, session, ())

    def _open_session(self, session: Path) -> tuple[Journal, bytes, bytes]:
        journal = Journal.load(session)
        backup = (session / "backup.bin").read_bytes()
        target = (session / "target.bin").read_bytes()
        if sha256(backup) != journal.backup_sha256 or sha256(target) != journal.target_sha256:
            raise Refused("backup.bin or target.bin does not match the journal")
        return journal, backup, target

    def _finish(self, journal: Journal, backup: bytes, target: bytes, wanted: bytes,
                session: Path, commit_sectors: tuple[int, ...]) -> int:
        rewrite = set(journal.rewrite)
        if rewrite and (journal.rewrite != [gate.TRAILER_SECTOR] or backup != target):
            raise Refused("this journal claims an identity rewrite that the session files do not show")
        with self._locked_spans() if rewrite else nullcontext():
            return self._finish_checked(journal, backup, target, wanted, session, commit_sectors, rewrite)

    def _finish_checked(self, journal: Journal, backup: bytes, target: bytes, wanted: bytes, session: Path,
                        commit_sectors: tuple[int, ...], rewrite: set[int]) -> int:
        self._check_family(backup=backup, wanted=wanted)
        self._refuse_holed(backup=backup, target=target)
        if not self._simulated() and layout.SIM_MODULE_AREA in changed_sectors(backup, target):
            raise Refused(f"the session changes {layout.SIM_MODULE_AREA:#x}, which is written on a simulated chip only")
        if not self._simulated() and journal.unit not in (None, self.config.unit):
            raise Refused(f"records: this session belongs to unit {journal.unit!r}, not {self.config.unit!r}")
        # A finished session written again is a new write. An interrupted one is judged by what it set out
        # to change, so that repairing a stray sector is never blocked half way.
        session_sectors = sorted({*changed_sectors(backup, target), *rewrite})
        finished = journal.complete
        self._check_route()
        restoring = wanted is backup
        if not restoring and not journal.emergency and (reason := ladder.calibration_problem(backup, target)):
            raise Refused(f"calibration area: {reason}")
        try:
            self._gate(session_sectors, backup, target, commit_sectors, needs=gate.REWRITE_NEEDS if rewrite else None,
                       rollback=restoring, waiver=(target, backup) if restoring else (backup, target),
                       restoring=restoring)
        except Refused as e:
            if journal.route == noprog.ROUTE and not self.route:  # a hint only: a file never selects the route
                raise Refused(f"{e}. This session was started with --no-programmer: give it again") from e
            raise
        # A new stage write (again after a finished one, or of a session the route did not start) is asked
        # for everything; finishing the route's own cut write, and any way back, is not.
        back = restoring or (journal.emergency and not finished)
        new = (bool(self.route) and not back
               and ladder.identify(backup, target) is not None
               and (finished or journal.route != noprog.ROUTE or journal.simulated is not False))
        if new:
            self._check_stage_write(backup, target)
        self.flash.prepare_write()
        self._check_chip()
        if reason := other_monitor(self._read, backup):  # a halted monitor cannot say which one it is
            raise Refused(reason)
        ours = set(session_sectors)
        # Sectors that were being written when a run stopped. Their cells may be weakly programmed and read
        # right only this once, so they are erased and written again whatever they read. Kept in the journal
        # until each has been written and read back, through any number of further interruptions.
        owed = set() if finished else {*journal.unsettled, journal.in_progress} - {None}
        journal.unsettled = sorted(owed)
        if not finished and journal.emergency:
            with self._route_log(journal, session, backup, new=False, back=True):
                return self._emergency(journal, session, restoring)
        # An interrupted resume or restore also rewrites sectors outside `ours`; its journal names them.
        cut = frozenset(ours | owed | set(journal.plan))
        current = forgive_padding(self.read_chip_twice(cut), wanted)
        stray = [s for s in changed_sectors(backup, current) if s not in ours]
        # A sector still owed outside the session's own is rewritten too; a refused one only by the repair.
        if self._refused(sorted({*stray, *(owed - ours)}), current, backup):
            if not finished:  # the damage is this unfinished write's own: put it back now
                with self._route_log(journal, session, backup, new=False, back=True):
                    return self._emergency(journal, session, restoring)
            raise Refused("a protected sector differs from the backup: use an external programmer")
        if stray:
            log.warning("Sectors outside the plan differ and will be rewritten",
                        sectors=[hex(s) for s in stray])
        # The boot-critical choice was made when the session was started.
        # Locked spans are carried from the backup, not the chip: a half-erased trailer sector is repaired.
        # A calibration copy with any sector to write is off while that goes on: its block is erased and written again.
        heads = {s for s in layout.calibration_heads([*changed_sectors(current, wanted), *owed])
                 if not calstore.blank_sector(wanted, s)}
        journal.plan = self._plan(current, wanted, True, commit_sectors,
                                  locked_span=self.config.locked_span, carry=backup, force=owed | heads)
        journal.classes = self._classes(journal.plan, backup, wanted)
        if finished:
            repair = rewrite and journal.plan and set(journal.plan) <= rewrite  # the same bytes as E5 wrote
            self._gate(journal.plan, current, wanted, commit_sectors, needs=gate.REWRITE_NEEDS if repair else None,
                       rollback=restoring, restoring=restoring)
        if self._simulated():
            journal.simulated = True  # never evidence for the ledger
        if owed:
            log.warning("Rewriting what was being written when a run stopped, whatever it reads",
                        sectors=[hex(s) for s in sorted(owed)])
        journal.done, journal.in_progress, journal.complete = [], None, False
        journal.restoring = restoring
        journal.save(session)
        with self._route_log(journal, session, wanted, new=new, back=back):
            return self._converge(current, wanted, journal, session, commit_sectors, tuple(sorted(owed)))

    def _refused(self, sectors: list[int], current: bytes, backup: bytes) -> list[int]:
        """Those of `sectors` that a normal write may not touch."""
        return [s for s in sectors if holes.sector_refusal([s]) or (not emergency.unrepairable(s) and
                layout.write_class(s, current, backup, locked_span=self.config.locked_span).reason)]

    def _emergency(self, journal: Journal, session: Path, restoring: bool) -> int:
        """emergency.repair from the backup this session saved. Returns when `restoring` asked for exactly
        that and got it; otherwise raises Repaired, or WriteFailed with what to do. Never resets."""
        backup = (session / "backup.bin").read_bytes()
        target = (session / "target.bin").read_bytes()
        if sha256(backup) != journal.backup_sha256:
            raise WriteFailed("backup.bin no longer matches the journal: do NOT remove power")
        if not self._simulated() and (reason := holes.image_refusal({"backup": backup})):
            raise WriteFailed(f"{reason}. Do NOT remove power")
        planned = {*changed_sectors(backup, target), *journal.rewrite}
        boots = bool((journal.backup_check or {}).get("boots", True))
        self._journal = (journal, session)
        try:
            written = emergency.repair(self, backup, journal, session,
                                       keep=set() if boots else planned, planned=planned)
        except BaseException as e:
            self._note("stop", journal.in_progress, f"repair: {type(e).__name__}: {e}")
            emergency.instructions(*filter(None, [journal.route]))  # the option to give again
            if isinstance(e, emergency.RepairStopped):
                raise WriteFailed(f"the repair did not finish: {e}. DO NOT REMOVE POWER; run resume") from e
            raise
        if not boots:
            raise WriteFailed("the stray damage is repaired. This session's backup does not boot, so the planned "
                              "sectors were left: do NOT remove power, run resume")
        if restoring:
            return written
        raise Repaired("a stray write stopped this run; the chip was written back to this session's backup and "
                       "verified whole. The target was NOT written. The monitor may now be power-cycled")

    # -- planning ---------------------------------------------------------------------------

    def _classes(self, plan: list[int], current: bytes, wanted: bytes) -> dict[str, str]:
        return {hex(s): layout.write_class(s, current, wanted, locked_span=self.config.locked_span).kind
                for s in plan}

    @staticmethod
    def _plan(current: bytes, wanted: bytes, allow_boot_critical: bool,
              commit_sectors: tuple[int, ...], *, locked_span: bool = False,
              carry: bytes | None = None, force: Iterable[int] = ()) -> list[int]:
        """Order: non-boot sectors first, then the boot-checked ones back to back, so the time in
        which the primary slot cannot boot is as short as it can be. A calibration copy's block is the
        last of the non-boot sectors: without it the copy does not count. Slot-header commit sectors
        follow; the commit-last class (the trailer sector, with locked_span) is written after all.
        `force`: sectors to write although they read as wanted; the same order and refusals apply."""
        if len(wanted) != layout.FLASH_SIZE or len(current) != layout.FLASH_SIZE:
            raise Refused("images must be 16 MB")
        sectors = sorted({*changed_sectors(current, wanted), *force})
        if reason := holes.sector_refusal(sectors):
            raise Refused(reason)
        for sector in sectors:
            if reason := layout.write_class(sector, carry or current, wanted, locked_span=locked_span).reason:
                raise Refused(f"sector {sector:#x} may not be written: {reason}")
        critical = set(boot_critical(current, sectors))
        if critical and not allow_boot_critical:
            raise Refused(f"{len(critical)} boot-checked sectors would change; "
                          "that needs --boot-critical")
        last = [s for s in sectors if layout.write_class(s, locked_span=locked_span).kind == "commit-last"]
        commit = [s for s in sectors if s in commit_sectors and s not in last]
        held = set(commit) | set(last)
        heads = layout.calibration_heads(sectors)
        others = sorted((s for s in sectors if s not in critical and s not in held), key=lambda s: (s in heads, s))
        return others + [s for s in sectors if s in critical and s not in held] + commit + last

    # -- writing ----------------------------------------------------------------------------

    def _converge(self, current: bytes, wanted: bytes, journal: Journal, session: Path,
                  commit_sectors: tuple[int, ...], unsettled: tuple[int, ...] = ()) -> int:
        if reason := holes.sector_refusal(journal.plan):  # the last guard before an erase
            raise Refused(reason)
        if layout.MODULE_AREA in journal.plan:
            self._check_module_landing(layout.MODULE_AREA)
        if self._simulated() and layout.SIM_MODULE_AREA in journal.plan:  # on a real chip: a repair only, as before
            self._check_module_landing(layout.SIM_MODULE_AREA)
        if journal.plan:
            self._check_chip()
            self.check_link(wanted, journal.plan)  # before the first erase
        # A commit sector (the second slot's header) is erased first: the slot is off until the end.
        disarm = [s for s in commit_sectors if s in journal.plan]
        self._journal = (journal, session)
        self.guard = Guard(self._read, current, unsettled, self._alive) if self.config.guard else None
        try:
            for sector in disarm:
                journal.in_progress = sector
                journal.save(session)
                self._erase(sector)
                if self.guard:
                    self.guard.wrote(sector, b"\xff" * layout.SECTOR)
            for sector in layout.calibration_heads(journal.plan):
                self._calibration_off(sector, wanted, current, journal, session)
            for number, sector in enumerate(journal.plan, 1):
                journal.in_progress = sector
                journal.record("sector_start", sector)
                journal.save(session)
                log.info("Writing sector", address=hex(sector), number=number,
                         total=len(journal.plan))
                self._write_sector(sector, wanted, current)
                journal.done.append(sector)
                journal.in_progress = None
                if sector in journal.unsettled:
                    journal.unsettled.remove(sector)
                journal.record("done", sector)
                journal.save(session)
            self._verify_chip(wanted)
        except Stray as e:
            self.guard = None
            self._note("warning", e.sector, str(e))
            log.error("Stray write, stopping all further writes", sector=hex(e.sector))
            written = self._emergency(journal, session, journal.restoring)
            return written
        except BaseException as e:
            self._note("stop", journal.in_progress, f"{type(e).__name__}: {e}")
            log.error("Write stopped, do NOT reset or power off the monitor",
                      session=str(session), sector=journal.in_progress,
                      sectors_done=len(journal.done), sectors_planned=len(journal.plan))
            raise
        journal.complete = True
        journal.save(session)
        log.info("Whole chip matches", sectors_written=len(journal.done))
        return len(journal.done)

    def _calibration_off(self, head: int, wanted: bytes, current: bytes, journal: Journal, session: Path) -> None:
        """Erase the block of a calibration copy, read back blank, before its tables change: a stop from here to the
        end leaves a copy that does not count, never an old block over new tables or the reverse."""
        if head not in journal.plan or (calstore.blank_sector(current, head) and head not in journal.unsettled):
            return
        log.info("Erasing the calibration's block first", address=hex(head))
        journal.in_progress = head
        journal.save(session)
        off = bytearray(wanted)
        off[head : head + layout.SECTOR] = b"\xff" * layout.SECTOR
        self._write_sector(head, bytes(off))

    def _simulated(self) -> bool:
        return getattr(getattr(self.flash, "transport", None), "simulated", False) is True

    def _check_module_landing(self, area: int) -> None:
        start, end = layout.module_landing(area)
        if self._read(start, end - start) != bytes(end - start):
            raise Refused(f"{start:#x}-{end:#x} is not zero: a repeated byte while writing the "
                          "module sector could change it")

    def _note(self, kind: str, sector: int | None, detail: str) -> None:
        """Record an event in the open session's journal; a journal that cannot be written must not hide the error."""
        if self._journal is None:
            return
        journal, session = self._journal
        try:
            journal.record(kind, sector, detail)
            journal.save(session)
        except (OSError, JournalError):
            log.error("Could not record a journal event", kind=kind)

    def _write_sector(self, sector: int, wanted: bytes, current: bytes | None = None) -> None:
        data = wanted[sector : sector + layout.SECTOR]
        fast = (self.config.fast_pages and current is not None
                and getattr(self.flash, "supports_full_pages", False))
        for attempt in range(1, self.config.sector_attempts + 1):
            try:
                self._erase(sector)
                if self._read(sector, layout.SECTOR) != b"\xff" * layout.SECTOR:
                    raise FlashError("sector is not blank after erase")
                for offset in range(0, layout.SECTOR, layout.PAGE):
                    page = data[offset : offset + layout.PAGE]
                    if page == b"\xff" * len(page):
                        continue
                    if self.guard:
                        self.guard.programming(sector + offset)
                    if fast and fast_page_ok(sector + offset, page, current, wanted):
                        self.flash.program_page(sector + offset, page, full=True)
                    else:
                        self.flash.program_page(sector + offset, page)
                # What each page could have hit is read here, once per sector, not after every page: that
                # keeps the time a boot-checked write is exposed to a power cut short (guard.py).
                if self.guard:  # a wrong middle address byte lands elsewhere in this 64 KB block
                    self.guard.block(sector)
                    self.guard.check()
                if self._read(sector, layout.SECTOR) != data:
                    raise FlashError("readback differs")
                if self.guard:
                    self.guard.wrote(sector, data)
                return
            except (FlashError, TimeoutError) as e:
                log.warning("Sector attempt failed", address=hex(sector), attempt=attempt,
                            reason=str(e))
                self._note("retry", sector, f"attempt {attempt}: {e}")
                self.flash.recover()
                if self.guard:  # before anything more is sent: a command may have gone elsewhere
                    self.guard.everything(sector)
                    self.guard.check()
                # a repair checks the link once per round, against the chip as it is
                if attempt < self.config.sector_attempts and not self.flash.grant:
                    try:  # do not repeat a write over a link that is losing or adding bytes
                        self.check_link(wanted, [sector])
                    except Refused as refused:
                        raise WriteFailed(str(refused)) from refused
        raise WriteFailed(f"sector {sector:#x} failed {self.config.sector_attempts} times")

    def _erase(self, sector: int) -> None:
        """Erase, then look at once for where a wrong address would have put it."""
        if self.guard:
            self.guard.erasing(sector)
        self.flash.erase_sector(sector)
        if self.guard:
            self.guard.check()

    def _verify_chip(self, wanted: bytes) -> None:
        """A corrupted address could have hit a sector outside the plan, so compare everything."""
        log.info("Verifying whole chip")
        raw = self._read(0, layout.FLASH_SIZE)
        actual = forgive_padding(raw, wanted)
        if wrong := changed_sectors(wanted, actual):
            # Read again before believing it, then report; resume or restore repairs.
            self._alive()  # a busy chip reads FF everywhere: wait for it, or give up without judging
            wrong = [s for s in wrong
                     if layout.sector_of(layout.PADDING_START) <= s < layout.PADDING_END  # compared, padding forgiven
                     or self._read(s, layout.SECTOR) != wanted[s : s + layout.SECTOR]]
        wrote = bool(self._journal and self._journal[0].plan)  # a run that wrote nothing repairs nothing
        if wrote and (refused := self._refused(wrong, actual, wanted)):
            check = Guard(self._read, wanted, alive=self._alive)  # confirmed by two more reads, or no repair
            if (found := next((s for s in refused if check.changed(s)), None)) is not None:
                raise ChangedElsewhere(found)
        if wrong:
            raise WriteFailed("chip differs from the wanted image at "
                              + ", ".join(hex(s) for s in wrong[:8]))

        if status := self.flash.status():  # it was 0x00 at the start; a damaged frame can be a WRSR
            raise WriteFailed(f"the flash status register reads {status:#04x} after the write, expected 0x00")
        self._post_verify(raw, actual, wanted)

    def _post_verify(self, raw: bytes, actual: bytes, wanted: bytes) -> None:
        """After the whole-chip compare: run the loader emulation and the resource checks on the
        READ-BACK (not on the image we meant to write), then report the next steps. A
        failure here raises WriteFailed. If the wanted image itself fails a check (an old or odd
        base being restored), that is not a write error and is only logged. Never resets."""
        problems = []
        slot = ""
        try:
            slot = loader_emu.boot(actual).slot
        except (loader_emu.WouldNotBoot, ImageError) as e:
            problems.append(f"the read-back would not boot: {e}")
        try:
            loader_emu.check_resources(actual)
        except (loader_emu.WouldNotBoot, ImageError) as e:
            problems.append(f"the read-back fails the resource checks: {e}")
        if problems:
            try:
                loader_emu.boot(wanted)
                loader_emu.check_resources(wanted)
            except (loader_emu.WouldNotBoot, ImageError):
                log.warning("The wanted image itself fails the loader checks", reasons=problems)
                problems = []
        if problems:
            raise WriteFailed("; ".join(problems))
        forgiven = sum(raw[at : at + layout.PAGE] != actual[at : at + layout.PAGE]
                       for at in range(layout.PADDING_START, layout.PADDING_END, layout.PAGE))
        self.post_verify = PostVerify(sha256(raw), sha256(wanted), raw == wanted, forgiven, slot,
                                      True)
        log.info("Read-back checked", boot_slot=slot, exact=raw == wanted, padding_forgiven=forgiven,
                 readback_sha256=self.post_verify.readback_sha256)
        for number, step in enumerate(NEXT_STEPS, 1):
            log.info("Next step", number=number, step=step)
