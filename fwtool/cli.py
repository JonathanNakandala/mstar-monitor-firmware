"""Back up, build and flash firmware for a Dell UP2718Q with firmware M2T102. EXPERIMENTAL and provided AS IS: a failed
write can leave the monitor dead, with no way to repair it at home. You do this at your own risk. Read
docs/tools/flash-tool.md and docs/recovery.md first.

Look and back up (these write no flash):
  fwtool identify                                            ask the connected monitor which one it is
  fwtool status [--image FILE]                               what is installed on the monitor, or in an image
  fwtool backup flash --unit LABEL                           read the whole chip twice into your private folder
  fwtool backup eeprom --unit LABEL                          the settings memory, guided
  fwtool backup verify|info DIR                              check or describe a backup (files only)
  fwtool backup copy-records OLD --unit LABEL                take over an existing record folder

Go back:
  fwtool stock menu-off|whole-chip ...                       make the image that switches the custom menu off, or
                                                             the plan for the whole chip as it was first read
  fwtool wake --unit LABEL                                   a healthy monitor that stays dark in programming mode
  fwtool restore flash|eeprom --help                         put a backup back

Build an image (files only):
  fwtool build --base DUMP --patch MANIFEST --out DIR
       --patch may be given more than once: one image with all of them
  fwtool scratch --base DUMP --out FILE                      base plus one test sector
  fwtool scratch --page --base DUMP --out FILE               the page-write practice sector 0xa03000
       instead; `flash --fast-pages` sends it as 16 whole-page commands (refused without that option)
  fwtool copy --base IMAGE --body menu.bin --info menu.json --copy a|b --sequence N --out FILE
       put one of the menu manager's code copies in IMAGE
  fwtool calibration --base IMAGE --block all.hdr2 --table reference=FILE --table zoned=FILE --copy a|b
       --sequence N --eeprom-backup DIR [--start MODE] --out FILE      put the HDR calibration in one of its
       two copies (0xa30000, 0xa40000). The per-unit number comes from the EEPROM backup and is not printed
  fwtool calibration --erase --base IMAGE --copy a|b --out FILE        that copy erased
  fwtool module --base DUMP --module FILE --out IMAGE        put a module in free flash
  fwtool disarm --base DUMP --out IMAGE                      erase the module's header
       --module-area 0x440000 for either: that image can be written to a simulated chip only
  fwtool round-trip --base DUMP                              repack with no patch
  fwtool slot-b --current DUMP --image IMAGE --out DIR       second-slot files
  fwtool slot-b ... --keep-header       new application for an armed slot, header unchanged
  fwtool verify-signature FILE --updater PROGRAM             check the signature in a Dell update file

Write:
  fwtool flash --base DUMP --target IMAGE                    dry run: shows the sectors
  fwtool flash ... --session NAME --unit LABEL --write [--boot-critical]   writes to the monitor
  fwtool resume  --session NAME --unit LABEL --write         finish an interrupted write
  fwtool restore --session NAME --unit LABEL --write         undo that write: return to the session backup
  fwtool identity-rewrite --base DUMP                        dry run (step trailer-rewrite)
  fwtool identity-rewrite ... --session NAME --unit LABEL --execute
                        erase the trailer sector 0x2c2000 and program the same bytes back
  fwtool quick-disarm                                        dry run: opens nothing
  fwtool quick-disarm --probe                                read only: time the steps, no reset
  fwtool quick-disarm --write --unit LABEL [--wait S]        change one byte of the module magic
  fwtool record STEP --unit LABEL ...                        add a record (dry run without --append)
  --simulate FILE   use a simulated chip holding FILE instead of the monitor

  fwtool flash ... --no-programmer --eeprom-backup DIR [--fwtool-report OUT/NAME.json]
                        a stage of the no-programmer ladder (ladder.py) WITHOUT the record programmer-proven. A
                        failed write can then leave the monitor permanently dead. Also needs the record hdmi-answers,
                        the records of the earlier stages and a typed sentence
  fwtool resume|restore ... --no-programmer      finish or undo such a write

  fwtool hdmi ...       the way over the HDMI cable, from a Linux computer (`fwtool hdmi --help`)

Every write to the monitor needs records of earlier steps for --unit (see `fwtool record --help`). Missing or damaged
records refuse. Backups, sessions and records are kept in ~/monitor-backups/LABEL/ (--folder or $MONITOR_BACKUPS_DIR for
another place); a new session is made there.

After a write whose whole-chip readback matched the 8051 is released and the monitor is NOT reset
(Dell's updater does not either): you take the power away. Halting and releasing run at 100 kHz, the
rest at 400 kHz, as in Dell's updater (--halt-khz). A session directory
(backup.bin, target.bin, journal.json) is used once. On macOS run writes under `caffeinate -i`.
"""

import argparse
import sys
from pathlib import Path

import structlog

from . import (advice, builder, calstore, codecopy, disarm, flasher, gate, helptext, holes, identity, inputs, isp, ladder,
               layout, model, module, noprog, power, private, report, slots, steps, usb_bridge)
from .fake import FakeBridge
from .firmware import app_stream, partition_stream, partitions, sha256
from .flash import FlashError
from .isp import HidTransport, IspFlash
from .journal import JournalError, write_durably
from .loader_emu import WouldNotBoot
from .logs import configure
from .manifest import ManifestError, PatchSet
from .outputs import OutputExists, write_new

log = structlog.stdlib.get_logger()

SCRATCH_SECTOR = gate.SCRATCH_SECTOR
PAGE_SCRATCH_SECTOR = gate.PAGE_SCRATCH_SECTOR


def _page_practice(args, base: bytes, target: bytes) -> int | None:
    """For a write of the page-write practice sector and nothing else: the number of whole-page commands.
    None for every other write. Refused without --fast-pages (it would go one byte per command and
    show nothing about page commands), and unless every page may be sent whole (flasher.fast_page_ok)."""
    if list(builder.changed_sectors(base, target)) != [PAGE_SCRATCH_SECTOR]:
        return None
    if not args.fast_pages:
        raise flasher.Refused(f"the page-write practice sector {PAGE_SCRATCH_SECTOR:#x} is written with "
                              "--fast-pages: without it every byte is its own command")
    pages = [at for at in range(PAGE_SCRATCH_SECTOR, PAGE_SCRATCH_SECTOR + layout.SECTOR, layout.PAGE)
             if target[at : at + layout.PAGE] != b"\xff" * layout.PAGE]
    if not all(len(target[at : at + layout.PAGE].rstrip(b"\xff")) == layout.PAGE
               and flasher.fast_page_ok(at, target[at : at + layout.PAGE], base, target) for at in pages):
        raise flasher.Refused("the page-write practice: not every page of the target would be one whole-page "
                              "command (use the image of `fwtool scratch --page` over the chip's own image)")
    return len(pages)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=helptext.epilog())
    p.add_argument("command", help="what to do; see the list below",
                   choices=["build", "scratch", "module", "disarm", "round-trip", "slot-b",
                            "flash", "resume", "restore", "quick-disarm", "identity-rewrite", "copy", "calibration"])
    for name, text in (
            ("base", "the image the chip holds now (a whole flash dump); the starting point of a new image"),
            ("out", "file to write (scratch, copy, module, disarm) or directory to write into (build, slot-b)"),
            ("current", "slot-b: the image the chip holds now"),
            ("image", "slot-b: the image that goes into the second slot"),
            ("target", "flash: the image to write"),
            ("session", "a name for this write, for example clamp: its backup, target and journal go to "
                        "FOLDER/LABEL/sessions/NAME. Used once, then by resume or restore (which also take a path)"),
            ("simulate", "use a simulated chip holding this file instead of the monitor; the file is "
                         "written back with the result"),
            ("module", "module: the packed module file")):
        p.add_argument(f"--{name}", type=Path, help=text)
    p.add_argument("--patch", type=Path, action="append", help="build: a patch manifest; repeatable")
    p.add_argument("--body", type=Path, help="copy: the code, as build_custom.py writes it")
    p.add_argument("--info", type=Path, help="copy: the json next to the body (entry, interface)")
    p.add_argument("--copy", choices=codecopy.NAMES, help="copy, calibration: which of the two copies")
    p.add_argument("--block", type=Path, help="calibration: the format 2 block (firmware/livecal/format2.py)")
    p.add_argument("--table", action="append", default=[], metavar="MODE=FILE",
                   help="calibration: the 3D table of reference or zoned, 29,664 bytes; repeatable")
    p.add_argument("--start", choices=["stock", "reference", "zoned", "pleasing"],
                   help="calibration: the mode after power-on; default: what the block says")
    p.add_argument("--erase", action="store_true", help="calibration: erase the copy instead of filling it")
    p.add_argument("--sequence", type=int, help="copy, calibration: of two valid copies the one with the higher number is used")
    p.add_argument("--module-area", type=lambda text: int(text, 0), default=layout.MODULE_AREA,
                   help="module/disarm: flash address of the module, 0x374000 (default) or 0x440000")
    p.add_argument("--programmer", action="store_true",
                   help="scratch: the content an external programmer writes to prove recovery (step programmer-proven)")
    p.add_argument("--page", action="store_true",
                   help=f"scratch: the page-write practice image instead: 16 full pages of mixed bytes in "
                        f"{PAGE_SCRATCH_SECTOR:#x}; `flash` writes it with --fast-pages")
    p.add_argument("--write", action="store_true",
                   help="flash/resume/restore/quick-disarm: really write the monitor's flash. Without it "
                        "nothing is sent")
    p.add_argument("--no-programmer", action="store_true",
                   help="flash/resume/restore: a ladder stage (or the way back) without the "
                        "record programmer-proven. A failed write can leave the monitor permanently dead")
    p.add_argument("--eeprom-backup", type=Path, help="--no-programmer, calibration: a complete EEPROM backup directory")
    p.add_argument("--fwtool-report", type=Path, help="--no-programmer: the <name>.json of `fwtool build`")
    p.add_argument("--execute", action="store_true",
                   help="identity-rewrite: really write the monitor's flash. Without it nothing is sent")
    p.add_argument("--unit", help="your label for the monitor; required with --write on a real monitor")
    p.add_argument("--folder", type=Path, help=f"where the private folders of all monitors are (default {private.DEFAULT}, "
                                               f"or ${private.ENV})")
    p.add_argument("--preflight-report", type=Path,
                   help="flash: the reviewed `mstarfw preflight --target usb --format json` report "
                        "(mstarfw.preflight-usb/1). Required with --write on a real monitor; checked "
                        "against fwtool's own plan before the first erase. With a dry run it only checks")
    p.add_argument("--build-report", type=Path,
                   help="flash: the build report of `mstarfw build run` (image hash, footprint); "
                        "checked when given")
    p.add_argument("--verify-report", type=Path,
                   help="flash: the `mstarfw.build.verify` report for the target; checked when given")
    p.add_argument("--locked-span", action="store_true",
                   help="flash/resume/restore: enforce the locked-span and commit-last classes (the "
                        "trailer sector becomes writable, written last)")
    p.add_argument("--i2c-khz", type=int, choices=sorted(HidTransport.SPEEDS), default=400,
                   help="USB bridge bus speed for reads, erase and program (Dell: 400). 100 is "
                        "UNTESTED for ISP and about 4x slower")
    p.add_argument("--halt-khz", type=int, choices=sorted(HidTransport.SPEEDS) + [0],
                   default=isp.DELL_HALT_KHZ,
                   help="bus speed while the cores are halted and released (Dell: 100, the "
                        "default); 0 keeps --i2c-khz for the whole session, as before")
    p.add_argument("--usb-read-wait", choices=HidTransport.READ_WAITS,
                   help="short (default): a status poll right after a clean read does not wait; back to fixed "
                        "after any failed read. fixed: every USB read first listens 20 ms for stale "
                        f"reports. Also ${HidTransport.READ_WAIT_ENV}")
    p.add_argument("--fast-pages", action="store_true",
                   help="one command per page where that is shown to be safe (fwtool/tests/test_fast_pages.py): "
                        "block offset 0x2d00 and up, landing pages all zero")
    p.add_argument("--no-link-test", action="store_true",
                   help="flash/resume/restore: do not check the link before writing")
    p.add_argument("--probe", action="store_true",
                   help="quick-disarm: talk to the monitor, read and time the steps, write nothing")
    p.add_argument("--wait", type=float, default=300.0,
                   help="quick-disarm: seconds to wait for the monitor")
    p.add_argument("--boot-critical", action="store_true",
                   help="allow sectors the boot loader checks")
    p.add_argument("--slot-b", action="store_true",
                   help="flash/resume: the target adds the second slot, write its header last")
    p.add_argument("--keep-header", action="store_true",
                   help="slot-b: update the slot in --current without changing its header (both images built by `fwtool build`)")
    p.add_argument("--no-reset", action="store_true", help="stay in ISP after success")
    p.add_argument("--no-halt", action="store_true",
                   help="do not halt the monitor's cores first (only for a unit that does not boot)")
    return p


def _require(p: argparse.ArgumentParser, args, *names: str) -> None:
    if missing := [f"--{n}" for n in names if getattr(args, n) is None]:
        p.error(f"{args.command} needs {', '.join(missing)}")


def _round_trip(base: bytes) -> None:
    for label, stream in [("app", app_stream(base))] + [
        (f"partition:{pid:04x}", partition_stream(base, part))
        for pid, part in partitions(base).items()
        if part.compressed and pid == 0x0820
    ]:
        packed, compressor = builder.compress(stream.data, stream.length)
        stock = base[stream.start : stream.start + stream.length]
        log.info("Repacked", component=label, stock_bytes=stream.length, new_bytes=len(packed),
                 identical=packed == stock, compressor=compressor)
    patch_set = PatchSet(name="round-trip", description="no patches", base_sha256=sha256(base),
                         patches=())
    _, report = builder.build(base, patch_set, recompress=("app", "partition:0820"))
    log.info("Round trip verified by the loader emulation",
             changed_sectors=len(report.changed_sectors),
             boot_critical_sectors=len(report.boot_critical_sectors))


def _device(args):
    """(flash, close). Opens the monitor unless --simulate."""
    if args.simulate:
        bridge = FakeBridge(args.simulate.read_bytes())
        flash = IspFlash(bridge, sleep=lambda _seconds: None, halt_cores=not args.no_halt,
                         halt_khz=args.halt_khz or None, work_khz=args.i2c_khz)
        return flash, lambda: write_durably(args.simulate, bytes(bridge.memory))
    # A cut write leaves the monitor halted: it cannot say which one it is. There the engine compares the start-up area
    # of the flash with the session's backup before it writes (Flasher._same_chip).
    device = usb_bridge.open_device() if args.command in ("resume", "restore") else model.open_confirmed()
    transport = HidTransport(device, khz=args.i2c_khz, read_wait=args.usb_read_wait)
    log.info("USB read wait", mode=transport.read_wait)
    transport.open()
    flash = IspFlash(transport, halt_cores=not args.no_halt, halt_khz=args.halt_khz or None,
                     work_khz=args.i2c_khz)
    return flash, device.close


def _quick_disarm(p: argparse.ArgumentParser, args) -> int:
    if args.probe and args.write:
        p.error("--probe is read only, do not give --write")
    if not (args.probe or args.write):
        log.info("Dry run, nothing is opened or sent. --write disarms, --probe only reads",
                 would_program=f"one byte {disarm.VALUE:#04x} at {disarm.AT:#x}", erase="nothing")
        return 0
    if args.simulate:
        bridge = FakeBridge(args.simulate.read_bytes())

        def open_flash():
            return IspFlash(bridge, sleep=lambda _seconds: None, halt_cores=not args.no_halt,
                            halt_khz=args.halt_khz or None, work_khz=args.i2c_khz), lambda: write_durably(
                args.simulate, bytes(bridge.memory))
    else:
        def open_flash():
            try:  # hid raises its own types, and RuntimeError while the device is absent
                device = model.open_confirmed()
                transport = HidTransport(device, read_timeout_ms=1000, khz=args.i2c_khz,
                                         read_wait=args.usb_read_wait)
                transport.open()
            except Exception as e:
                raise OSError(str(e)) from e
            return IspFlash(transport, halt_cores=not args.no_halt, halt_khz=args.halt_khz or None,
                            work_khz=args.i2c_khz), device.close
    if args.write and not args.simulate:
        disarm.permit(args.unit, ledger_dir=_records(args))  # refuse now, not after waiting for the monitor
    disarm.run(open_flash, write=args.write, reset=not args.no_reset, wait=args.wait, unit=args.unit,
               ledger_dir=None if args.simulate else _records(args) if args.write else None)
    return 0


def commit_sectors_of(args) -> tuple[int, ...]:
    return (slots.SLOT_DESCRIPTOR,) if args.slot_b else ()


def _review(args) -> report.Review | None:
    if args.preflight_report is None:
        return None
    return report.Review.load(args.preflight_report, args.build_report, args.verify_report)


def _dry_run_review(args, base: bytes, target: bytes, commit: tuple[int, ...]) -> int:
    """Check the reports against fwtool's own plan of base -> target, offline. 0 when they hold."""
    review = _review(args)
    if bad := review.check_images(base, target):
        for reason in bad:
            log.error("Report refused", reason=reason)
        return 1
    plan = flasher.Flasher._plan(base, target, True, commit, locked_span=args.locked_span)
    classes = {s: layout.write_class(s, base, target, locked_span=args.locked_span).kind for s in plan}
    critical = set(builder.boot_critical(base, plan))
    if bad := review.check_plan(plan, classes, critical, ordered=not commit):
        for reason in bad:
            log.error("Report disagrees with fwtool's plan", reason=reason)
        return 1
    log.info("Reports match fwtool's own plan", plan_id=review.preflight.get("plan_id"),
             verdict=review.preflight.get("verdict"), classes=review.table(plan, classes))
    return 0


def _check_monitor(**images: bytes) -> None:
    """The engine's monitor check on the files alone, so that a dry run says it too, before anything is opened."""
    registry, family = identity.Registry(), flasher.Config().family
    try:
        registry.check_family(family)
        registry.check_images(family, images)
    except identity.IdentityRefused as e:
        raise flasher.Refused(str(e)) from e


def _advise(args, error: Exception) -> None:
    """After a refusal: how to go on, when the reason is another monitor or a menu nobody reviewed."""
    if isinstance(error.__cause__, identity.SignedMonitor):
        log.warning(advice.SIGNED)
    elif isinstance(error.__cause__, identity.OtherMonitor):
        log.warning(advice.OTHER_MONITOR)
    elif args.command == "flash" and args.no_programmer and isinstance(error, flasher.Refused):
        if digest := ladder.unreviewed_copy(inputs.read(args.base), inputs.read(args.target)):
            log.warning(advice.unreviewed_menu(digest))


def _records(args) -> Path | None:
    """Where this monitor's records are. None without --unit: the gate then says what is missing."""
    if not args.unit:
        return None
    try:
        return private.of(args.unit, args.folder).records
    except private.PlaceRefused as e:
        raise flasher.Refused(str(e)) from e


def _session(args) -> Path:
    """The session directory. A new write to a real monitor makes it in the monitor's private folder, so that `wake`,
    `status` and the next write know about it; resume and restore take any existing one."""
    if args.simulate:
        return args.session
    try:
        sessions = private.of(args.unit, args.folder).sessions
        bare = len(args.session.parts) == 1 and not args.session.is_absolute()
        path = sessions / args.session if bare else args.session.expanduser().resolve()
        if args.command in ("flash", "identity-rewrite"):
            if path.parent.resolve() != sessions.resolve():
                raise flasher.Refused(f"a new session is made in {sessions}: give --session a plain name")
            private.of(args.unit, args.folder).create("sessions")
        return path
    except private.PlaceRefused as e:
        raise flasher.Refused(str(e)) from e


def _identity_recorded(args, needs: tuple[str, ...] = gate.IDENTITY) -> None:
    registry = identity.Registry()
    family = flasher.Config().family
    try:
        gate.check(args.unit, needs, family=family, chip=registry.profiles[family]["chip"], directory=_records(args))
    except gate.GateError as e:
        raise flasher.Refused(str(e)) from e


def _route(args) -> noprog.Route | None:
    return noprog.Route(args.eeprom_backup, args.fwtool_report) if args.no_programmer else None


def _write(args) -> int:
    commit = (slots.SLOT_DESCRIPTOR,) if args.slot_b else ()
    if not args.simulate:  # before the device is opened; the engine checks the rest
        _identity_recorded(args, gate.REWRITE_NEEDS if args.command == "identity-rewrite" else gate.IDENTITY)
        if args.command in ("flash", "identity-rewrite"):
            images = {n: inputs.read(path) for n, path in (("base", args.base), ("target", args.target)) if path}
            if reason := holes.image_refusal(images):
                raise flasher.Refused(reason)
    session = _session(args)
    records = None if args.simulate else _records(args)
    flash, close = _device(args)
    engine = flasher.Flasher(flash, flasher.Config(link_frames=0 if args.no_link_test else 1000,
                                                   fast_pages=args.fast_pages,
                                                   locked_span=args.locked_span, unit=args.unit),
                             no_programmer=_route(args), ledger_dir=records)
    try:
        if args.command == "flash":
            engine.apply(inputs.read(args.target), inputs.read(args.base), session,
                         allow_boot_critical=args.boot_critical, commit_sectors=commit,
                         review=_review(args))
        elif args.command == "identity-rewrite":
            engine.rewrite_trailer(inputs.read(args.base), session, review=_review(args))
        elif args.command == "resume":
            engine.resume(session, commit_sectors=commit)
        else:
            engine.restore(session)
        if not args.no_reset:  # only reached when the whole chip was read back and matched
            # Dell's updater never sends 0x24 after a write: release the
            # 8051 and leave the scaler as Dell does. The user power-cycles.
            halted = flash.halted
            state = ("Chip verified but the 8051 could NOT be released"
                     if not flash.release() and halted else "Chip verified and the 8051 released")
            log.info(f"{state}. The monitor was NOT reset. {power.AFTER_A_GOOD_WRITE}")
    finally:
        close()
    return 0


def _identity_rewrite(p: argparse.ArgumentParser, args) -> int:
    _require(p, args, "base")
    if args.write:
        p.error("identity-rewrite takes --execute, not --write")
    _check_monitor(base=inputs.read(args.base))
    if not args.execute:
        base = inputs.read(args.base)
        if reason := holes.image_refusal({"base": base}):
            raise flasher.Refused(reason)
        log.info("Dry run, nothing is opened or sent. --execute rewrites", sector=hex(gate.TRAILER_SECTOR),
                 content="the bytes the chip already holds", needs=[steps.name(e) for e in gate.REWRITE_NEEDS])
        if args.preflight_report is not None and (bad := _review(args).check_images(base, base)):
            for reason in bad:
                log.error("Report refused", reason=reason)
            return 1
        return 0
    _require(p, args, "session")
    if args.preflight_report is None and not args.simulate:
        raise flasher.Refused("--execute needs --preflight-report: the reviewed mstarfw preflight --target usb "
                              "report of --base against itself")
    return _write(args)


def _calibration(p: argparse.ArgumentParser, args) -> int:
    _require(p, args, "base", "out", "copy")
    base = inputs.read(args.base)
    if args.erase:
        if args.block or args.table or args.start or args.sequence is not None:
            p.error("--erase takes no block, table, start or sequence")
        image = calstore.erase(base, args.copy)
    else:
        _require(p, args, "block", "sequence", "eeprom_backup")
        if not 1 <= args.sequence < 1 << 31:
            p.error("--sequence: 1 or higher")
        tables = {}
        for word in args.table:
            mode, _, path = word.partition("=")
            if mode not in calstore.format2().TABLE_AT or not path or mode in tables:
                p.error("--table reference=FILE or zoned=FILE, each once")
            tables[mode] = Path(path).read_bytes()
        image = calstore.install(base, app_stream(base).data, args.block.read_bytes(), tables, args.copy,
                                 args.sequence, args.eeprom_backup, args.start)
    if reason := ladder.calibration_problem(base, image):
        raise calstore.CalibrationError(reason)
    write_new({args.out: image})
    # No block CRC here: it covers the per-unit number.
    log.info("Image written; `fwtool flash` writes it", out=str(args.out),
             sectors=[hex(s) for s in builder.changed_sectors(base, image)])
    return 0


def _run(p: argparse.ArgumentParser, args) -> int:
    if args.no_programmer and args.command not in ("flash", "resume", "restore"):
        p.error("--no-programmer belongs to flash, resume and restore")
    if (args.fwtool_report or args.eeprom_backup and args.command != "calibration") and not args.no_programmer:
        p.error("--eeprom-backup and --fwtool-report belong to --no-programmer")
    if (args.block or args.table or args.start or args.erase) and args.command != "calibration":
        p.error("--block, --table, --start and --erase belong to calibration")
    if args.command == "calibration":
        return _calibration(p, args)
    if args.programmer and args.command != "scratch":
        p.error("--programmer belongs to scratch")
    if args.page and args.command != "scratch":
        p.error("--page belongs to scratch")
    if args.execute and args.command != "identity-rewrite":
        p.error("--execute belongs to identity-rewrite")
    if args.command == "identity-rewrite":
        return _identity_rewrite(p, args)
    if args.command == "build":
        _require(p, args, "base", "patch", "out")
        image, report = builder.build(inputs.read(args.base), PatchSet.load_all(args.patch))
        args.out.mkdir(parents=True, exist_ok=True)
        write_new({args.out / f"{report.name}.bin": image,
                   args.out / f"{report.name}.json": report.model_dump_json(indent=2).encode()})
        log.info("Written", directory=str(args.out), sectors=[hex(s) for s in report.changed_sectors])
        return 0
    if args.command == "scratch":
        _require(p, args, "base", "out")
        image = bytearray(inputs.read(args.base))
        if args.page:
            if args.programmer:
                p.error("scratch takes --page or --programmer, not both")
            image[PAGE_SCRATCH_SECTOR : PAGE_SCRATCH_SECTOR + layout.SECTOR] = gate.PAGE_PATTERN
            write_new({args.out: bytes(image)})
            log.info("Page-write practice image written; `flash --fast-pages` writes it",
                     address=hex(PAGE_SCRATCH_SECTOR))
            return 0
        image[SCRATCH_SECTOR : SCRATCH_SECTOR + layout.SECTOR] = (
            gate.PROGRAMMER_PATTERN if args.programmer else bytes(range(256)) * 16)
        write_new({args.out: bytes(image)})
        log.info("Scratch image written", address=hex(SCRATCH_SECTOR))
        return 0
    if args.command == "copy":
        _require(p, args, "base", "out", "body", "info", "copy", "sequence")
        base = inputs.read(args.base)
        image = codecopy.install(base, inputs.read(args.body), args.info.read_text(), args.copy, args.sequence)
        write_new({args.out: image})
        at = layout.CODE_COPIES[codecopy.NAMES.index(args.copy)]
        digest = ladder.copy_digest(image[at : at + layout.CODE_COPY_BYTES])
        log.info("Image written; `fwtool flash` writes it", out=str(args.out), body_digest=digest,
                 sectors=[hex(s) for s in builder.changed_sectors(base, image)])
        if digest not in ladder.LINTED_BODIES:
            log.warning("The slot lint passed this body.\n" + advice.unreviewed_menu(digest))
        return 0
    if args.command == "quick-disarm":
        return _quick_disarm(p, args)
    if args.command in ("module", "disarm"):
        _require(p, args, "base", "out", *(["module"] if args.command == "module" else []))
        base = inputs.read(args.base)
        packed = None
        if args.command == "module":
            packed = inputs.read(args.module)
            module.unpack(packed, ladder.loader_app_id(base))
        image = module.install(base, packed, args.module_area)
        write_new({args.out: image})
        log.info("Image written", out=str(args.out),
                 sectors=[hex(s) for s in builder.changed_sectors(base, image)])
        return 0
    if args.command == "round-trip":
        _require(p, args, "base")
        _round_trip(inputs.read(args.base))
        return 0
    if args.command == "slot-b":
        _require(p, args, "current", "image", "out")
        if reason := holes.image_refusal({"--current": inputs.read(args.current)}):
            raise flasher.Refused(reason)  # these files are for a programmer, which writes every byte
        if args.keep_header:
            updated = slots.update_second_slot(inputs.read(args.current), inputs.read(args.image))
            args.out.mkdir(parents=True, exist_ok=True)
            write_new({args.out / "slot-b-update.bin": updated})
            log.info("Slot update written", directory=str(args.out))
            return 0
        combined = slots.add_second_slot(inputs.read(args.current), inputs.read(args.image))
        armed = slots.arm(combined)
        args.out.mkdir(parents=True, exist_ok=True)
        write_new({args.out / "with-slot-b.bin": combined,
                   args.out / "programmer-only-sector-0x10000.bin": slots.armed_descriptor_sector(combined),
                   args.out / "programmer-only-armed-full.bin": armed})
        log.info("Second slot files written", directory=str(args.out))
        return 0
    if args.command == "flash":
        _require(p, args, "base", "target")
        _check_monitor(base=inputs.read(args.base), target=inputs.read(args.target))
        if not args.write:
            base, target = inputs.read(args.base), inputs.read(args.target)
            if reason := holes.image_refusal({"base": base, "target": target}):
                raise flasher.Refused(reason)
            plan = flasher.Flasher._plan(base, target, True, commit_sectors_of(args),
                                         locked_span=args.locked_span)
            critical = builder.boot_critical(base, plan)
            needs = gate.required(plan, base, target, commit=bool(set(commit_sectors_of(args)) & set(plan)))
            if args.no_programmer:
                what = noprog.judge(plan, base, target, noprog.e0_sha256(args.unit, _records(args)))
                if plan and what is None:
                    raise flasher.Refused("no-programmer route: this is no stage of the ladder, nor stock put back "
                                          "over one")
                stage = ladder.BY_NAME.get(what)
                if stage and (bad := noprog.forward_problems(_route(args), base, target,
                                                             noprog.e0_sha256(args.unit, _records(args)))):
                    raise flasher.Refused("no-programmer route: " + "; ".join(bad))
                needs = tuple(n for n in needs if n != gate.RECOVERY)
                also = [gate.VIDEO_ISP]
                if stage:
                    also += ladder.records_before(stage)
                    also.append("the typed sentence: " + noprog.phrase(stage))
                log.warning("No-programmer route: a proven chip programmer is not asked for. A failed write can leave the monitor "
                            "permanently dead", writes=what,
                            also_needs=[steps.name(e) for e in also])
            if reason := ladder.calibration_problem(base, target):
                raise flasher.Refused(f"calibration area: {reason}")
            practice = _page_practice(args, base, target)
            log.info("Dry run, nothing is opened or sent", sectors=[hex(s) for s in plan],
                     boot_critical=len(critical),
                     protected_floor=hex(layout.WRITE_FLOOR),
                     needs=[steps.name(e) for e in needs], **({} if practice is None else {"whole_page_commands": practice}))
            if args.preflight_report is not None:
                return _dry_run_review(args, base, target, commit_sectors_of(args))
            return 0
        _require(p, args, "session")
        _page_practice(args, inputs.read(args.base), inputs.read(args.target))  # refuses it without --fast-pages
        if args.preflight_report is None and not args.simulate:
            raise flasher.Refused("--write needs --preflight-report: the reviewed mstarfw preflight "
                                  "--target usb report for this base and target (a bare --write is "
                                  "refused on a real monitor)")
    else:
        _require(p, args, "session")
        if not args.write:
            log.info("Dry run, nothing is opened or sent. Add --write", session=str(args.session))
            return 0
    return _write(args)


def _separate(argv: list[str]):
    """The commands with a parser of their own, as (run, arguments), or None. `restore flash` and `restore eeprom` put a
    backup back; `restore --session` undoes one write and belongs to the main parser."""
    match argv[:2]:
        case ["verify-signature", *_]:
            from . import sigverify as m
        case ["record", *_]:
            from . import record as m
        case ["backup", *_]:
            from . import backup as m
        case ["status" | "identify" | "wake", *_]:
            from . import look as m
            return m.run, argv
        case ["stock", *_]:
            from . import stock as m
        case ["restore", "flash" | "eeprom"]:
            from . import putback as m
        case _:
            return None
    return m.run, argv[1:]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["hdmi"]:
        from .hdmi import cli as hdmi
        return hdmi.main(argv[1:])
    if found := _separate(argv):
        run, rest = found
        return run(rest)
    p = parser()
    args = p.parse_args(argv)
    configure()
    try:
        return _run(p, args)
    except (builder.BuildError, slots.SlotError, WouldNotBoot, ManifestError, JournalError,
            module.ModuleError, report.ReportError, codecopy.CopyError, calstore.CalibrationError,
            flasher.Refused, OutputExists, inputs.NotForFlash, model.OtherMonitor,
            usb_bridge.NotOneMonitor, private.PlaceRefused) as e:
        log.error("Stopped", reason=str(e), error_type=type(e).__name__)
        _advise(args, e)
        if (args.command == "flash" and args.write or args.execute) and isinstance(
                e, (flasher.Refused, model.OtherMonitor, usb_bridge.NotOneMonitor)):
            log.warning("This run erased and programmed nothing, but may have left the processors halted. "
                        "If an earlier write was interrupted, do NOT power off: use resume")
        if args.command in ("resume", "restore"):  # an earlier write was cut off
            log.error("The chip may still be half written. Do NOT reset or power off the monitor; "
                      "run resume or restore again")
        return 1
    except flasher.Repaired as e:
        log.error("Stopped after an emergency repair", result=str(e))
        return 3
    except disarm.DisarmError as e:
        log.error("Disarm not confirmed", reason=str(e))
        return 2
    except (flasher.WriteFailed, FlashError, TimeoutError, OSError, KeyboardInterrupt) as e:
        if isinstance(e, FileNotFoundError) and not (args.write or args.execute) and args.command not in ("resume", "restore"):
            log.error("Stopped: a file was not found. This run changed nothing on a monitor", reason=str(e))
            return 1
        log.error("Failed. Do NOT reset or power off the monitor; run resume or restore",
                  reason=str(e), error_type=type(e).__name__)
        return 2
