"""`fwtool record`: write down that a step was done on your monitor, deliberately and with evidence.

  fwtool record two-reads --unit LABEL --jedec ID --dump READ1 --dump READ2 --outcome pass
  fwtool record programmer-proven --unit LABEL --dump P1 --dump P2 --dump WRITTEN --dump RESTORED --outcome pass
  fwtool record STEP --unit LABEL --session DIR --outcome pass
  fwtool record STEP --unit LABEL (--session DIR | --dump FILE) --outcome fail|aborted|recovered

Without --append it only checks the evidence and shows the record. No write does this by itself, and
this command opens no device. It cannot see the monitor: the outcome is your statement (the picture,
the menu, the power cycle), the files only show what was read or written. A later fail revokes an
earlier pass. A pass needs a session made on the real chip for this unit:

  two-reads            two separate whole-chip reads, equal; --jedec is the id you read from this unit. `fwtool backup
                       flash` makes both files and shows the command
  rehearsal            a finished run with nothing to write
  test-sector          the scratch sector written, then restored
  programmer-proven    a proven recovery route, shown with an external programmer (not over USB), in this order:
        P1, P2    two programmer reads, equal to each other and to the reads of two-reads
        WRITTEN   a programmer read after the programmer wrote the scratch sector with the content of
                  `fwtool scratch --programmer`: only that sector differs from P1
        RESTORED  a programmer read after the programmer put that sector back: equal to P1
      A pass also says that the monitor then started normally. No other evidence is accepted
  first-data-write     a finished write to sectors the boot loader does not check
  trailer-rewrite      one uninterrupted `fwtool identity-rewrite` of the trailer sector
  clamp-works          a finished write that added the record-select clamp and nothing else; a pass says that the
                       monitor was off and on again and the picture and menu work
  loader-works         a finished write of the boot-checked sector 0x30000 that leaves the fail-safe loader
                       (patches/safe_loader.json) on the chip; a pass says the same as for the clamp
  fixes-work, manager-works, menu-a-works, menu-b-works
                       a finished write of exactly that ladder stage (ladder.py): fixes bundle, menu manager, code
                       copy A, code copy B; a pass says that you saw it work on the monitor
  calibration-a-works, calibration-b-works
                       a finished write of calibration copy A or B, or a finished erase of it; a pass says that the
                       monitor was off and on again and works (and, after a write, that the calibrated modes were seen)
  hdmi-answers         for --no-programmer: --log is the saved output of `fwtool hdmi wait` (Linux, HDMI), started with
                       mains out: silence, then the flash id, the same again after the hold, and the reset.
                       A pass says that mains was plugged in during the run and the monitor then started normally

A pass of clamp-works to calibration-b-works from a --no-programmer session asks for hdmi-answers where the other
route asks for programmer-proven, and the session must then be exactly that ladder stage.
"""

import argparse
from datetime import UTC, datetime
from pathlib import Path

import structlog

from . import gate, helptext, holes, identity, ladder, layout, ledger, noprog, private, stages, steps
from .builder import boot_critical, changed_sectors
from .firmware import sha256
from .journal import NAME, Journal, JournalError
from .logs import configure

log = structlog.stdlib.get_logger()

FAMILY = "dell-up2718q"


class RecordError(Exception):
    """The evidence does not support the record. Nothing was added."""


STEPS = (*gate.ORDER, gate.VIDEO_ISP, *gate.STAGE_RECORDS)


def _step(word: str) -> str:
    try:
        found = steps.code(word)
    except ValueError:
        found = None
    if found not in STEPS:
        raise argparse.ArgumentTypeError(f"no such step: {word}. The steps are {steps.names(STEPS)}")
    return found


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool record", description=__doc__, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=helptext.command_epilog("record"))
    p.add_argument("experiment", metavar="STEP", type=_step,
                   help="which step the record is for: " + steps.names(STEPS))
    p.add_argument("--log", type=Path, help="hdmi-answers: the saved output of `fwtool hdmi wait`")
    p.add_argument("--unit", required=True, help="your own label for the monitor, not its serial number")
    p.add_argument("--folder", type=Path, help=f"where the private folders are (default {private.DEFAULT}, or "
                                               f"${private.ENV})")
    p.add_argument("--outcome", required=True, choices=ledger.OUTCOMES, help="what you saw happen")
    p.add_argument("--session", type=Path, help="the session directory of the step")
    p.add_argument("--dump", type=Path, action="append", default=[], help="a whole-chip read; two-reads needs two, programmer-proven four")
    p.add_argument("--jedec", help="two-reads: the flash id read from this unit, 6 hex digits")
    p.add_argument("--append", action="store_true", help="really add the record (default: only check)")
    return p


def _identity_evidence(registry: identity.Registry, chip: dict, args) -> str:
    """Check the two reads of two-reads; returns their sha256."""
    if args.jedec != chip["jedec"]:
        raise RecordError(f"--jedec must be the id read from this unit; {FAMILY} has {chip['jedec']}, got {args.jedec}")
    if len(args.dump) != 2 or args.session is not None:
        raise RecordError("two-reads takes exactly two --dump files and no --session")
    first, second = args.dump
    if first.samefile(second):
        raise RecordError("the two --dump files are the same file: read the chip twice")
    data = first.read_bytes()
    if data != second.read_bytes():
        raise RecordError("the two reads differ")
    if len(data) != int(chip["flash_bytes"]) or len(set(data[:0x10000])) == 1:
        raise RecordError("this is not a whole read of the chip (wrong size, or blank)")
    registry.check_images(FAMILY, {"dump": data})
    if reason := holes.image_refusal({"dump": data}):
        raise RecordError(reason)
    return sha256(data)


def _recovery_evidence(registry: identity.Registry, chip: dict, unit: dict, args) -> tuple[str, str]:
    """(sha256 of the read after the programmer's write, sha256 of the first read) of programmer-proven."""
    if len(args.dump) != 4 or args.session is not None:
        raise RecordError("programmer-proven takes four --dump files (two programmer reads, one after the write, one after the "
                          "restore) and no --session")
    if any(a.samefile(b) for i, a in enumerate(args.dump) for b in args.dump[i + 1 :]):
        raise RecordError("each --dump must be its own file: read the chip each time")
    first, second, written, restored = (path.read_bytes() for path in args.dump)
    if first != second or first != restored:
        raise RecordError("both first reads and the read after the restore must be equal")
    if len(first) != int(chip["flash_bytes"]) or len(written) != len(first):
        raise RecordError("these are not whole reads of the chip")
    registry.check_images(FAMILY, {"dump": first})
    if reason := holes.image_refusal({"dump": first, "written": written}):
        raise RecordError(reason)
    e0 = [r for r in unit["records"] if r["experiment"] == "E0" and r["outcome"] == "pass"]
    if not e0 or e0[-1].get("image_sha256") != sha256(first):
        raise RecordError("the programmer reads differ from the chip as two-reads recorded it: either the programmer reads "
                          "wrongly or the chip changed since (record a new two-reads)")
    scratch = slice(gate.SCRATCH_SECTOR, gate.SCRATCH_SECTOR + layout.SECTOR)
    if list(changed_sectors(first, written)) != [gate.SCRATCH_SECTOR] or written[scratch] != gate.PROGRAMMER_PATTERN:
        raise RecordError(f"the read after the write must differ in sector {gate.SCRATCH_SECTOR:#x} only and hold "
                          "the content of `fwtool scratch --programmer`")
    return sha256(written), sha256(first)


def _startup_evidence(chip: dict, args) -> str:
    """sha256 of the log of a startup catch (hdmi-answers). Judged from its lines only."""
    if args.log is None or args.session is not None or args.dump:
        raise RecordError("hdmi-answers takes --log and no --session or --dump")
    data = args.log.read_bytes()
    answer = bytes.fromhex(chip["jedec"]).hex(" ")
    lines = data.decode("utf-8", "replace").splitlines()
    wanted = (lambda s: "no answer (" in s, lambda s: s.endswith(f"s  {answer}"),
              lambda s: s.endswith(f"again after the hold: {answer}"), lambda s: s.endswith("reset sent and acknowledged"))
    at = 0
    for line in lines:
        if at < len(wanted) and wanted[at](line.rstrip()):
            at += 1
        elif at == 0 and line.rstrip().endswith(answer):
            break  # it answered before any silence: the monitor was already on
    if at != len(wanted):
        raise RecordError("the log does not show silence, then the flash id, the id again after the hold, and the "
                          "reset (start `fwtool hdmi wait` with mains out, then plug mains in)")
    return sha256(data)


def _session_evidence(args) -> tuple[str, str]:
    """(journal sha256, target sha256) of a session that supports a pass of args.experiment."""
    if args.session is None or args.dump:
        raise RecordError(f"{steps.name(args.experiment)} takes --session and no --dump")
    journal = Journal.load(args.session)
    backup = (args.session / "backup.bin").read_bytes()
    target = (args.session / "target.bin").read_bytes()
    if sha256(backup) != journal.backup_sha256 or sha256(target) != journal.target_sha256:
        raise RecordError("backup.bin or target.bin does not match the journal")
    if journal.simulated is not False:
        raise RecordError("the session was run on a simulated chip, or does not say: it is not evidence")
    if journal.unit != args.unit or journal.family != FAMILY:
        raise RecordError(f"the session belongs to unit {journal.unit!r} of family {journal.family!r}")
    if not journal.complete:
        raise RecordError("the session did not finish: only fail, aborted or recovered can be recorded")
    changed = list(changed_sectors(backup, target))
    route = journal.route == noprog.ROUTE
    if args.experiment in gate.STAGE_RECORDS or (route and args.experiment in (gate.CLAMP_CONFIRMED,
                                                                              gate.LOADER_CONFIRMED)):
        stage = ladder.identify(backup, target)
        if stage is None or stage.record != args.experiment:
            raise RecordError(f"{steps.name(args.experiment)} is a write of exactly its ladder stage; this session is "
                              f"{stage.title if stage else 'no stage'}")
    done = [e.sector for e in journal.events if e.kind == "done"]
    if args.experiment == "E1":
        if backup != target or journal.plan or done or journal.rewrite:
            raise RecordError("rehearsal is a run with nothing to write; this session changes sectors")
    elif args.experiment == "E5":
        starts = [e.sector for e in journal.events if e.kind == "sector_start"]
        if backup != target or journal.rewrite != [gate.TRAILER_SECTOR]:
            raise RecordError("trailer-rewrite is `fwtool identity-rewrite`; this session is not one")
        if journal.restoring or starts != [gate.TRAILER_SECTOR] or done != [gate.TRAILER_SECTOR] \
                or any(e.kind == "stop" for e in journal.events):
            raise RecordError("trailer-rewrite is one uninterrupted rewrite: record aborted or recovered and run it again")
    elif args.experiment == "E2":
        if changed != [layout.sector_of(gate.SCRATCH_SECTOR)]:
            raise RecordError(f"test-sector changes the scratch sector {gate.SCRATCH_SECTOR:#x} only")
        if not journal.restoring or done.count(gate.SCRATCH_SECTOR) < 2:
            raise RecordError("test-sector is written AND restored: run `fwtool restore` on the session first")
    elif args.experiment == "E3":
        if not changed or gate.required(changed, backup, target) != (*gate.BASIC, gate.RECOVERY):
            raise RecordError("first-data-write changes only firmware data sectors the boot loader does not check")
    elif args.experiment == gate.CLAMP_CONFIRMED:
        if not stages.is_clamp_change(backup, target, changed, forward_only=True):
            raise RecordError("clamp-works is a write that adds the record-select clamp and nothing else")
    elif args.experiment == gate.LOADER_CONFIRMED:
        if stages.LOADER_SECTOR not in boot_critical(target, changed) or not stages.holds_loader(target):
            raise RecordError("loader-works is a write of sector 0x30000 that leaves the fail-safe loader on the chip")
    if args.experiment in ("E3", gate.CLAMP_CONFIRMED, gate.LOADER_CONFIRMED, *gate.STAGE_RECORDS):
        if journal.restoring or not set(changed) <= set(done):
            raise RecordError("the session does not show every changed sector as written")
    return sha256((args.session / NAME).read_bytes()), journal.target_sha256


def _other_evidence(args) -> tuple[str, str | None]:
    """For fail, aborted and recovered, which only take away: hash what there is."""
    if args.log is not None and args.session is None and not args.dump:
        return sha256(args.log.read_bytes()), None
    if (args.session is None) == (len(args.dump) != 1):
        raise RecordError("give either --session or one --dump")
    if args.session is not None:
        return sha256((args.session / NAME).read_bytes()), None
    return sha256(args.dump[0].read_bytes()), None


def add(args) -> dict:
    """Check the evidence and, with --append, write the record. Returns the record."""
    registry = identity.Registry()
    chip = registry.check_family(FAMILY)["chip"]
    directory = private.of(args.unit, args.folder).records
    led = ledger.load(directory)  # a damaged ledger raises: it is never written over
    unit = next((u for u in led.units if u["label"] == args.unit), None)
    if unit is not None and (unit["family"], unit["jedec"], unit["size"]) != (FAMILY, chip["jedec"], int(chip["flash_bytes"])):
        raise RecordError(f"unit {args.unit!r} is recorded with another family or chip")
    if unit is None and not (args.experiment == "E0" and args.outcome == "pass"):
        raise RecordError(f"no unit {args.unit!r} in the records: the first one is a passing two-reads")
    if args.log is not None and args.experiment != gate.VIDEO_ISP:
        raise RecordError("--log belongs to hdmi-answers")
    if args.outcome != "pass":
        session, image = _other_evidence(args)
    elif args.experiment == "E0":
        session = image = _identity_evidence(registry, chip, args)
    else:
        # A pass counts only in ladder order.
        before = gate.BEFORE[args.experiment]
        if args.session is not None and Journal.load(args.session).route == noprog.ROUTE:
            before = tuple(gate.VIDEO_ISP if e == gate.RECOVERY else e for e in before)
        if missing := [e for e in before if not gate.passed(unit["records"], e)]:
            raise RecordError(f"record {steps.names(missing)} first")
        if args.experiment == gate.RECOVERY:
            session, image = _recovery_evidence(registry, chip, unit, args)
        elif args.experiment == gate.VIDEO_ISP:
            session, image = _startup_evidence(chip, args), None
        else:
            session, image = _session_evidence(args)
    record = {"experiment": args.experiment, "outcome": args.outcome,
              "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "session_sha256": session}
    if image is not None:
        record["image_sha256"] = image
    if unit is None:
        led.add_unit(args.unit, FAMILY, chip["jedec"], int(chip["flash_bytes"]))
    if args.append:
        led.append(args.unit, record)
        log.info("Recorded", unit=args.unit, records=str(led.path), **{**record, "experiment": steps.name(args.experiment)})
    else:
        log.info("Dry run, nothing added. --append adds the record", unit=args.unit, records=str(led.path),
                 **{**record, "experiment": steps.name(args.experiment)})
    return record


def run(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    configure()
    try:
        add(args)
    except (RecordError, ledger.LedgerError, private.PlaceRefused, JournalError, identity.IdentityRefused, OSError) as e:
        log.error("Not recorded", reason=str(e), error_type=type(e).__name__)
        return 1
    return 0
