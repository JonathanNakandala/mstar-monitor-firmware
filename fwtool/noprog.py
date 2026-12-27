"""The "no programmer" route: the stages of ladder.py written without E10.

For somebody without a flash programmer: every stage can be installed without one, knowing
that a failed write can then leave the monitor permanently dead. The route is taken only when a caller
passes a Route (`--no-programmer`); nothing in a file selects it.

What is waived: E10, and nothing else, for a write that (by the bytes) performs a ladder stage, undoes
one from its session, or puts back the chip as E0 read it within the ladder's sectors. Every other
write is judged as before. A new stage write also needs the checks of `check_forward`: the records of
every earlier stage, the image last seen working as base, and the typed sentence naming the stage.
E20 and E21 are ledger records of this route; neither is ever a substitute for E10.
"""

import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import structlog
from pydantic import ValidationError

from . import calstore, gate, ladder, layout, ledger, steps
from .builder import changed_sectors
from .eeprom import regions
from .eeprom.manifest import Backup, BackupError
from .firmware import sha256
from .journal import NAME, Journal
from .manifest import BuildReport

log = structlog.stdlib.get_logger()

ROUTE = "no-programmer"
WARNING = (
    "NO PROGRAMMER ROUTE. You are about to change what the monitor runs when it starts.",
    "If this write fails and the monitor then does not start, and it does not answer over the USB or "
    "video cable, it stays dead. With the monitor closed there is NO way to recover it. It could be "
    "permanently dead.",
    "Nothing this tool does removes that risk. Use a UPS. Keep USB and HDMI connected. Do not touch "
    "the power until the tool says so.",
)


def phrase(stage: ladder.Stage) -> str:
    """What the user types, exactly, before a new write of `stage` on this route."""
    return f"I am writing {stage.title}, and I accept that my monitor may be left permanently dead"


class NotAccepted(Exception):
    """A requirement of the route is not met. Nothing was erased or programmed."""


@dataclass(frozen=True)
class Route:
    eeprom_backup: Path | None = None  # a folder written by `fwtool backup eeprom`
    fwtool_report: Path | None = None  # <name>.json as `fwtool build` wrote it
    ask: Callable[[str], str] | None = None  # None: the terminal


def judge(sectors: Sequence[int], before: bytes, after: bytes, e0_sha256: str | None) -> str | None:
    """What writing `sectors` to turn `before` into `after` is, for this route: "recovery" (back to the
    chip as E0 read it), the name of a ladder stage, "removal" (takes a stage away), or None (not
    covered). Never a sector that no stage writes."""
    if not sectors or not set(sectors) <= ladder.all_sectors():
        return None
    if e0_sha256 is not None and sha256(after) == e0_sha256:
        return "recovery"
    if stage := ladder.identify(before, after):
        return stage.name
    if ladder.identify(after, before):
        return "removal"
    return None


def undoes_stage(sectors: Sequence[int], chip_target: bytes, backup: bytes, e0_sha256: str | None) -> bool:
    """Whether restoring `backup` over a session's `chip_target` is covered: the session performed a
    ladder stage, or its backup is the chip as E0 read it."""
    if not sectors or not set(sectors) <= ladder.all_sectors():
        return False
    return sha256(backup) == e0_sha256 or ladder.identify(backup, chip_target) is not None


def e0_sha256(label: str | None, directory: Path | None = None) -> str | None:
    """The chip as the unit's latest passing E0 read it."""
    led, _reason = ledger.load_or_empty(directory, label=label)
    reads = [r for r in led.records_for(label) if r["experiment"] == "E0" and r["outcome"] == "pass"]
    return reads[-1].get("image_sha256") if reads else None


def report_problem(path: Path | None, base: bytes, target: bytes, stock_sha256: str | None = None,
                   stage: ladder.Stage = ladder.STAGES[0]) -> str | None:
    """Why `path` does not show that the target is a flashfit build (refit.py). The clamp is
    built over `base`; a later stage is built over stock (`stock_sha256`, when known) and written over
    the stage before it."""
    if path is None:
        return "give --fwtool-report, the <name>.json that `fwtool build` wrote next to the image"
    try:
        report = BuildReport.model_validate_json(path.read_text())
    except (OSError, ValueError, ValidationError) as e:
        return f"the build report {path} cannot be used: {e}"
    first = stage is ladder.STAGES[0]
    expected_base = sha256(base) if first else stock_sha256 or report.base_sha256
    if (report.base_sha256, report.image_sha256) != (expected_base, sha256(target)):
        return "the build report is of another base or target image"
    if [(c.name, c.compressor) for c in report.components] != [("app", "flashfit")]:
        return ("the build report must show the application, and only it, stored with compressor flashfit; "
                f"it shows {[(c.name, c.compressor) for c in report.components]}")
    if first and list(report.changed_sectors) != list(changed_sectors(base, target)):
        return "the build report lists other sectors than the two images differ in"
    return None


def eeprom_problem(directory: Path | None) -> str | None:
    """Why `directory` is not a complete EEPROM backup: every region, verified, and matching its hash."""
    if directory is None:
        return "give --eeprom-backup, the folder of a complete EEPROM backup (`fwtool backup eeprom`)"
    try:
        backup = Backup.load(directory)
        if not backup.manifest.complete:
            return f"the EEPROM backup {directory} is marked incomplete"
        for region in regions.REGIONS:
            backup.data(region.name)
    except (BackupError, OSError, ValueError) as e:
        return f"the EEPROM backup {directory} is not complete: {e}"
    return None


def forward_problems(route: Route, base: bytes, target: bytes, stock_sha256: str | None = None) -> list[str]:
    """The checks of a new stage write that need only files (also run by the dry run)."""
    stage = ladder.identify(base, target)
    if stage is None:
        sectors = list(changed_sectors(base, target))
        return ["this route writes only the stages of its ladder, each over the one before it, from the "
                f"record-select clamp on: these images are none of them (sectors "
                f"{', '.join(map(hex, sectors[:8])) or 'none'})"]
    report = report_problem(route.fwtool_report, base, target, stock_sha256, stage) if stage.built else None
    return [p for p in (report, eeprom_problem(route.eeprom_backup), other_monitor(route, target, stage)) if p]


def other_monitor(route: Route, target: bytes, stage: ladder.Stage) -> str | None:
    """Why a calibration's 3D tables do not belong to the monitor of the EEPROM backup. None for every other stage."""
    names = [f"cal-{n}" for n in calstore.NAMES]
    if stage.name not in names or ladder.erases_calibration(target, stage):
        return None
    copy = calstore.block_of(target, layout.CALIBRATION_COPIES[names.index(stage.name)])
    return calstore.unit_problem(copy, route.eeprom_backup)


def seen_working(records: list[dict], stage: ladder.Stage) -> set[str]:
    """Images that the ledger holds as seen working, at the stage before `stage` (the last one that
    cannot be left out) or any after it."""
    back = ladder.STAGES.index(stage) - 1
    while back > 0 and ladder.STAGES[back].optional:
        back -= 1
    later = ladder.STAGES[max(back, 0):]
    return {r["image_sha256"] for s in later if gate.passed(records, s.record)
            for r in [[r for r in records if r["experiment"] == s.record][-1]] if "image_sha256" in r}


def last_written(records: list[dict]) -> set[str]:
    """The image this route wrote and verified last, whatever was then seen on the monitor."""
    log = [r for r in records if r["experiment"] == gate.ROUTE_LOG]
    return {log[-1]["image_sha256"]} if log and log[-1]["outcome"] == "pass" and "image_sha256" in log[-1] else set()


def ledger_problems(unit: str | None, base: bytes, target: bytes, stage: ladder.Stage, directory: Path | None = None) -> list[str]:
    led, reason = ledger.load_or_empty(directory, label=unit)
    records = [] if reason else led.records_for(unit)
    wanted = (gate.VIDEO_ISP, *ladder.records_before(stage))
    out = [f"no record of {steps.name(e)} for unit {unit!r}: {gate.MEANING[e]}" + (f" ({reason})" if reason else "")
           for e in wanted if not gate.passed(records, e)]
    if stage is ladder.STAGES[0]:
        if sha256(base) != e0_sha256(unit, directory):
            out.append("--base is not the chip as this unit's latest two reads found it")
    elif ladder.erases_calibration(target, stage) and sha256(base) in last_written(records):
        pass  # a calibration that turned out bad is never recorded as seen working, and must still be erasable
    elif sha256(base) not in seen_working(records, stage):
        out.append(f"--base is not an image the records hold as seen working just before {stage.title}")
    return out


def _terminal(prompt: str, *, real: bool) -> str:
    if real and not sys.stdin.isatty():
        raise NotAccepted("the acknowledgement is typed at a terminal; standard input is not one")
    print(prompt, flush=True)
    return input("> ")


def acknowledge(route: Route, stage: ladder.Stage, *, real: bool) -> None:
    for line in WARNING:
        log.warning(line)
    wanted = phrase(stage)
    prompt = (f"This is {stage.title}. The monitor may be left permanently dead.\n"
              f"To go on, type this sentence exactly (anything else stops):\n{wanted}")
    try:
        answer = route.ask(prompt) if route.ask else _terminal(prompt, real=real)
    except (EOFError, KeyboardInterrupt) as e:
        raise NotAccepted("no acknowledgement was typed") from e
    if answer.strip() != wanted:
        raise NotAccepted("that is not the sentence: nothing was written")


def check_forward(route: Route, base: bytes, target: bytes, *, unit: str | None, real: bool,
                  directory: Path | None = None) -> None:
    """Every requirement of a new stage write; the typed sentence last. Raises NotAccepted."""
    stock = e0_sha256(unit, directory) if real else None  # a simulated chip has no ledger
    problems = forward_problems(route, base, target, stock)
    stage = ladder.identify(base, target)
    if real and stage is not None:
        problems += ledger_problems(unit, base, target, stage, directory)
    if problems or stage is None:
        raise NotAccepted("no-programmer route: " + "; ".join(problems))
    acknowledge(route, stage, real=real)


# -- the ledger trail ----------------------------------------------------------------------------


def _note(unit: str, outcome: str, journal_at: Path, image: bytes, directory: Path | None) -> None:
    led = ledger.load(directory, label=unit)
    led.append(unit, {"experiment": gate.ROUTE_LOG, "outcome": outcome,
                      "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "session_sha256": sha256((journal_at / NAME).read_bytes()),
                      "image_sha256": sha256(image)})


@contextmanager
def logged(unit: str, journal: Journal, session: Path, wanted: bytes, *, new: bool, back: bool,
           directory: Path | None = None, repaired: type[BaseException]) -> Iterator[None]:
    """E21 records around one write on this route: "aborted" before the first erase (it stays if the
    run dies), then "pass" ("recovered" for a write `back` to what was there) or "fail". A ledger that
    cannot be written stops a `new` stage write; it never stops or interrupts finishing or undoing one."""
    journal.route = ROUTE
    journal.save(session)

    def note(outcome: str, must: bool = False) -> None:
        try:
            _note(unit, outcome, session, wanted, directory)
        except (ledger.LedgerError, OSError) as e:
            if must:
                raise NotAccepted(f"the record file cannot take this write: {e}") from e
            log.error("Could not add the route record to the ledger; going on", reason=str(e))

    note("aborted", must=new)
    try:
        yield
    except repaired:
        note("recovered")
        raise
    except BaseException:
        note("fail")
        raise
    note("recovered" if back else "pass")
