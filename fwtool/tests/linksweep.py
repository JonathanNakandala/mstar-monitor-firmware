"""Run every writing operation of fwtool through `fwtool.cli` under one link fault at a time and judge
what is left: the claim, the message, the flash, and whether `resume` and `restore` finish the job.

Synthetic images only, built by the caller (`cases`). Nothing is opened: the chip is a fake.
"""

import dataclasses
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

import structlog

from fwtool import builder, cli, disarm, flasher, layout, loader_emu, module
from fwtool.firmware import ImageError, partitions
from fwtool.isp import IspFlash
from fwtool.journal import Journal, JournalError

from linkfaults import ANY_KINDS, FLASH_KINDS, READ_KINDS, WRITE_KINDS, Fault, FaultyBridge

LINK_FRAMES = 3
DO_NOT = "Do NOT reset"


@dataclasses.dataclass
class Case:
    name: str
    base: bytes  # what the chip holds when the session is started
    target: bytes
    flags: tuple[str, ...] = ()
    command: str = "flash"  # flash, resume or restore
    start: tuple[bytes, Path] | None = None  # resume, restore: the interrupted chip and its session


@dataclasses.dataclass
class Verdict:
    case: str
    fault: Fault
    fired: bool
    code: int | None  # fwtool's exit status; None: an exception got out of cli.main
    message: str
    state: str  # base, target, loader-passes, app-unchecked, app-stops, window, or something worse
    findings: list[str]


def padding_forgiven(chip: bytes, wanted: bytes) -> bytes:
    with structlog.testing.capture_logs():
        return flasher.forgive_padding(chip, wanted)


def passes_loader(chip: bytes) -> bool:
    try:
        loader_emu.boot(chip)
        return True
    except (loader_emu.WouldNotBoot, ImageError):
        return False


def data_partition_sectors(image: bytes, sectors: set[int]) -> list[int]:
    """Those of `sectors` inside a partition of the table: data the loader does not check."""
    try:
        parts = partitions(image).values()
    except ImageError:
        return []
    return sorted(s for s in sectors
                  if any(p.address < s + layout.SECTOR and s < p.address + p.length for p in parts))


def classify(chip: bytes, base: bytes, target: bytes, start: bytes | None = None,
             app_boots: Callable[[bytes], bool] | None = None) -> str:
    """base and target: all of it. loader-passes: only planned sectors differ and the loader emulation
    boots it. A data partition (OSD strings) left part way is not judged by the loader: app-unchecked without
    `app_boots` (an emulator boot of the application), else app-stops or loader-passes. window: it does not boot, but is a state a power cut in this plan also leaves, or the
    session being finished already started from one (`start`)."""
    chip = padding_forgiven(chip, base)
    if chip == base:
        return "base"
    if padding_forgiven(chip, target) == target:
        return "target"
    planned = set(builder.changed_sectors(base, target))
    if stray := [hex(s) for s in builder.changed_sectors(base, chip) if s not in planned]:
        return f"outside the plan: {stray[:4]}"
    if passes_loader(chip):
        if not data_partition_sectors(base, planned):
            return "loader-passes"
        if app_boots is None:
            return "app-unchecked"
        return "loader-passes" if app_boots(chip) else "app-stops"
    if start is not None and not passes_loader(padding_forgiven(start, base)):
        return "window"
    size = layout.SECTOR
    mixed = [hex(s) for s in planned if chip[s : s + size] not in (base[s : s + size], target[s : s + size])]
    if not builder.boot_critical(base, list(planned)) or len(mixed) > 1:
        return f"does not boot, outside the power-cut model: in flight {mixed[:4]}"
    return "window"


class Patched:
    """cli talks to `bridge`; its sleeps, the link test length and the simulator file write are cut."""

    def __init__(self, bridge) -> None:
        self.bridge = bridge

    def __enter__(self):
        self.saved = (cli.FakeBridge, cli.write_durably, cli.configure, cli.flasher.Config)
        config = self.saved[3]
        cli.FakeBridge = lambda _image: self.bridge
        cli.write_durably = lambda _path, _data: None
        cli.configure = lambda: None
        cli.flasher.Config = lambda **kw: config(**{**kw, "link_frames": LINK_FRAMES})
        return self

    def __exit__(self, *_exc):
        cli.FakeBridge, cli.write_durably, cli.configure, cli.flasher.Config = self.saved


class Runner:
    def __init__(self, work: Path) -> None:
        self.work = work
        self.dummy = work / "sim.bin"
        self.dummy.write_bytes(b"")
        self.files: dict[str, tuple[Path, Path]] = {}

    def images(self, case: Case) -> tuple[Path, Path]:
        if case.name not in self.files:
            paths = self.work / f"{case.name}.base", self.work / f"{case.name}.target"
            paths[0].write_bytes(case.base)
            paths[1].write_bytes(case.target)
            self.files[case.name] = paths
        return self.files[case.name]

    def cli(self, bridge, command: str, case: Case, session: Path):
        """(exit status or None, everything logged)."""
        argv = [command, "--simulate", str(self.dummy), "--session", str(session), "--write"]
        if command == "flash":
            base, target = self.images(case)
            argv += ["--base", str(base), "--target", str(target), *case.flags]
        elif command == "resume":
            argv += [f for f in case.flags if f == "--slot-b"]
        with Patched(bridge), structlog.testing.capture_logs() as logs:
            try:
                code = cli.main(argv)
            except Exception as e:  # what the user would see as a traceback
                code = None
                logs.append({"event": "uncaught", "reason": f"{type(e).__name__}: {e}"})
        return code, logs

    def run(self, case: Case, fault: Fault | None, *, restore: bool = False,
            bridge: FaultyBridge | None = None) -> Verdict:
        session = Path(tempfile.mkdtemp(dir=self.work))
        try:
            chip = case.base
            if case.start is not None:
                chip = case.start[0]
                shutil.copytree(case.start[1], session, dirs_exist_ok=True)
            bridge = bridge or FaultyBridge(chip, fault)
            code, logs = self.cli(bridge, case.command, case, session)
            return self.judge(case, fault, bridge, code, logs, session, restore)
        finally:
            shutil.rmtree(session, ignore_errors=True)

    def judge(self, case, fault, bridge, code, logs, session, restore) -> Verdict:
        chip = bytes(bridge.memory)
        wanted = case.base if case.command == "restore" else case.target
        stops = [e for e in logs if e.get("log_level") == "error" or e["event"] == "uncaught"]
        message = "; ".join(f"{e['event']} | {e.get('reason', '')}" for e in stops)
        state = classify(chip, case.base, case.target, case.start[0] if case.start else None)
        found = []
        right = padding_forgiven(chip, wanted) == wanted
        if code is None:
            found.append("traceback instead of a message")
        if code == 0 and not right:
            found.append("FALSE SUCCESS")
        if code != 0 and not stops:
            found.append("failed without a message")
        if code != 0 and not right and state not in ("base", "target") and DO_NOT not in message:
            found.append("flash changed and no do-not-reset warning")
        # app-unchecked and app-stops: like window, allowed only with the do-not-reset warning above
        if state not in ("base", "target", "loader-passes", "app-unchecked", "app-stops", "window"):
            found.append(state)
        if bridge.unhalted:
            found.append(f"erase or program with a processor running: {len(bridge.unhalted)}")
        if bridge.hazards:
            found.append(f"chip acted on hazardous opcodes {sorted(set(bridge.hazards))}")
        claimed = [e for e in logs if e["event"].startswith("Chip verified and the 8051 released")]
        if claimed and any(e["event"] == "Could not release the 8051" for e in logs):
            found.append("says the 8051 was released after the release failed")
        if code != 0 and (not right or (session / "journal.json").exists()):
            found += self.recover(case, bridge, session, restore)
        return Verdict(case.name, fault, bool(bridge.fired), code, message, state, found)

    def recover(self, case: Case, bridge, session: Path, restore: bool) -> list[str]:
        """The link is good again and the monitor was never unpowered."""
        bridge.heal()
        if not (session / "journal.json").exists():
            start = case.start[0] if case.start else case.base
            return [] if bytes(bridge.memory) == start else ["flash changed and no journal"]
        try:
            Journal.load(session)
        except JournalError as e:
            return [f"journal unusable: {e}"]
        out = []
        kept = bytes(bridge.memory), session.parent / (session.name + "-r")
        if restore:
            shutil.copytree(session, kept[1])
        back = "restore" if case.command == "restore" else "resume"
        code, logs = self.cli(bridge, back, case, session)
        wanted = case.base if back == "restore" else case.target
        if code != 0 or padding_forgiven(bytes(bridge.memory), wanted) != wanted:
            out.append(f"{back} did not finish: {code} {[e.get('reason') for e in logs if e.get('log_level') == 'error']}")
        if restore:
            other = FaultyBridge(kept[0])
            code, logs = self.cli(other, "restore", case, kept[1])
            if code != 0 or padding_forgiven(bytes(other.memory), case.base) != case.base:
                out.append(f"restore did not return to the backup: {code}")
            shutil.rmtree(kept[1], ignore_errors=True)
        return out

    def trace(self, case: Case) -> tuple[list, int]:
        """The transport calls and the number of flash operations of a run without a fault."""
        bridge = FaultyBridge(case.start[0] if case.start else case.base)
        bridge.trace = []
        verdict = self.run(case, None, bridge=bridge)
        if verdict.code != 0 or verdict.findings:
            raise RuntimeError(f"{case.name}: the clean run fails: {verdict}")
        return bridge.trace, bridge.operations


def signatures(trace: list) -> dict[tuple, list[int]]:
    """Steps grouped by what is being done there, so that equal steps can be sampled. The length of
    the read a command belongs to is part of the group."""
    length = [0] * len(trace)
    for i, (direction, _channel, data) in enumerate(trace):
        if direction == "r":
            for j in range(max(0, i - 2), min(len(trace), i + 2)):
                length[j] = int.from_bytes(data, "big")
    groups: dict[tuple, list[int]] = {}
    for i, (direction, channel, data) in enumerate(trace):
        head = data[:2] if direction == "w" else b""
        groups.setdefault((direction, channel, head, length[i]), []).append(i + 1)
    return groups


def faults_for(trace: list, operations: int, *, per_group: int, bulk: int, seed: int) -> list[Fault]:
    """`per_group` steps of each kind of step (0: all of them), `bulk` of each step of a 64 KB read."""
    import random

    rng = random.Random(seed)
    out = []
    for (direction, _channel, _head, length), steps in signatures(trace).items():
        keep = bulk if length == 0x10000 else per_group
        if keep and len(steps) > keep:
            steps = sorted({steps[0], steps[-1], *rng.sample(steps, max(0, keep - 2))})
        kinds = (WRITE_KINDS if direction == "w" else READ_KINDS) + ANY_KINDS
        out += [Fault(kind, step, seed) for step in steps for kind in kinds]
    ops = range(1, operations + 1)
    if per_group and operations > 4 * per_group:
        ops = sorted({1, 2, operations - 1, operations, *rng.sample(range(1, operations + 1), 4 * per_group)})
    return out + [Fault(kind, op, seed) for op in ops for kind in FLASH_KINDS]


# -- the quick disarm has its own loop and its own flash writes ----------------------------------------------


def run_disarm(image: bytes, fault: Fault | None, bridge: FaultyBridge | None = None,
               replug: bool = False) -> Verdict:
    """`disarm.run` as `fwtool quick-disarm --write` calls it. `replug`: a disconnect ends when the
    device is next opened."""
    bridge = bridge or FaultyBridge(image, fault)
    now = [0.0]

    def open_flash():
        if bridge.gone:
            if not replug:
                raise OSError("no device")
            bridge.gone = False
        return IspFlash(bridge, sleep=lambda _s: None), lambda: None

    def sleep(seconds):
        now[0] += seconds

    outcome, code, message = None, 0, ""
    with structlog.testing.capture_logs():
        try:
            outcome = disarm.run(open_flash, write=True, wait=0.5, clock=lambda: now[0], sleep=sleep)
        except disarm.DisarmError as e:
            code, message = 2, str(e)
        except Exception as e:
            code, message = None, f"{type(e).__name__}: {e}"
    chip = bytes(bridge.memory)
    armed = chip[layout.MODULE_AREA : layout.MODULE_AREA + 4] == module.MAGIC
    changed = builder.changed_sectors(image, padding_forgiven(chip, image))
    state = "base" if not changed else "target" if not armed else "changed, still armed"
    found = []
    if code is None:
        found.append("traceback instead of a message")
    if outcome is not None and armed:
        found.append(f"FALSE SUCCESS: {outcome}")
    expected = bytearray(image)
    expected[disarm.AT] &= disarm.VALUE
    if changed and padding_forgiven(chip, image) != bytes(expected):
        found.append(f"flash other than the one byte changed: {[hex(s) for s in changed]}")
    if bridge.unhalted:
        found.append("programmed with a processor running")
    if code == 2 and armed:  # it must be possible to try again
        bridge.heal()
        again = run_disarm(bytes(bridge.memory), None, bridge)
        if again.code != 0:
            found.append(f"a second attempt fails: {again.message}")
    return Verdict("quick-disarm", fault, bool(bridge.fired), code, message, state, found)
