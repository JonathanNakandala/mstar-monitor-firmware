"""`fwtool backup eeprom` and `fwtool restore eeprom`: the monitor's settings memory, step by step.

The settings memory (EEPROM) holds your settings and the factory calibration of this one monitor. No copy of that
calibration exists anywhere else. A computer can read it only while the monitor is in factory mode, and switching that on
changes three settings, which you put back by hand at the end.
"""

import argparse
import json
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .. import health, model, power, private, readonly, usb_bridge
from . import backup as reading
from . import protocol, regions, restore, stored
from .config import Config
from .device import BankNotSelected, GateClosed, Monitor
from .manifest import BackupError

ON = "factory-mode-on.json"  # in the private folder's settings/, while factory mode may be on
DONE = "factory-mode-off-{}.json"
PHRASE = "ENTER FACTORY MODE"
OVERRIDE = "--i-accept-untested-eeprom-restore"
DEFAULT_REGION = "settings_contrast"
RESTORABLE = [r.name for r in regions.REGIONS if r.restorable]
NOTED = {"EA": "Smart HDR", "E4": "Uniformity Compensation"}  # what factory mode changes and DDC/CI can read
FAILURES = (health.Unfinished, model.OtherMonitor, private.PlaceRefused, usb_bridge.NotOneMonitor, BackupError,
            BankNotSelected, GateClosed, protocol.BadReply, restore.Refused, TimeoutError, OSError)

BEFORE = """\
BEFORE YOU START. This needs the monitor's FACTORY MODE, and switching that on changes three of your settings:

  Smart HDR                  is switched off
  Uniformity Compensation    is switched off
  Input Source, Auto Select  is switched off

Switching factory mode off does NOT put them back. You do that in the monitor's own menu at the end; you get a list.
  1. Look up and write down now: Auto Select (no computer can read it), Smart HDR (Off, Normal or Vivid), Uniformity
     Compensation, the preset, and PIP/PBP.
  2. Keep a picture on the screen the whole time: no screen saver, no sleep. It takes about 15 minutes.
  3. Do not touch the monitor's buttons. In factory mode they open a menu that overwrites the factory calibration."""

PUT_BACK = """\
PUT BACK BY HAND, in the monitor's own menu, in this order:
  1. PIP/PBP: off
  2. Input Source > Auto Select: as you wrote it down
  3. Smart HDR: as you wrote it down ({hdr})
  4. Uniformity Compensation: as you wrote it down ({uniformity})
  5. PIP/PBP: as it was
Then: """ + power.UNPLUG + "."

STILL_ON = """\
FACTORY MODE MAY STILL BE ON. Do not touch the monitor's buttons: in this mode they can overwrite the factory calibration.
Taking the power away does not end it. Keep the USB cable in and run:
  fwtool backup eeprom --unit {label}{folder} --factory-mode-off"""

UNTESTED = """\
WARNING. THIS HAS NEVER BEEN TRIED ON A MONITOR. Writing the settings memory back was only run in the emulator and on a
made-up monitor. If it goes wrong:
  * the FACTORY CALIBRATION of this monitor can be lost. It exists nowhere else: neither Dell's updates nor this project
    can bring it back;
  * the monitor may NOT START again, and then this way back is gone too, because it needs a running monitor.
If only your settings are wrong, set them by hand in the menu instead."""


def say(text: str) -> None:
    print(text, flush=True)


def _terminal(prompt: str) -> str:
    if not sys.stdin.isatty():
        raise restore.Refused("the confirmation is typed at a terminal; standard input is not one")
    say(prompt)
    return input("> ")


class Session:
    """Factory mode with a way out. `open_device` gives the USB handle of a monitor that said what it is."""

    def __init__(self, folder: private.Folder, option: Path | None, open_device: Callable[[], object], config: Config) -> None:
        self.folder, self.open_device, self.config = folder, open_device, config
        self.option = f" --folder '{option}'" if option else ""
        self.monitor: Monitor | None = None
        self.leave_on: str | None = None  # set by a restore that must not end factory mode yet

    @property
    def marker(self) -> Path:
        return self.folder.kind("settings") / ON

    def connect(self) -> Monitor:
        self.close()
        self.monitor = Monitor(self.open_device(), self.config)
        self.monitor.open()
        return self.monitor

    def close(self) -> None:
        if self.monitor is not None:
            try:
                self.monitor.dev.close()
            except Exception:  # the USB library raises its own types
                pass
            self.monitor = None

    def note(self) -> dict[str, int]:
        """The settings that can be read and that factory mode changes. Refuses when one of them does not answer."""
        found = {}
        for code, name in NOTED.items():
            try:
                result, _most, current = self.monitor.get_vcp(int(code, 16))
            except (protocol.BadReply, TimeoutError) as e:
                raise restore.Refused(f"{name} could not be read, so it could not be put back. Nothing was changed") from e
            if result:
                raise restore.Refused(f"the monitor does not answer for {name}. Nothing was changed")
            found[code] = current
        return found

    def noted(self) -> dict[str, int]:
        """What the run that left the marker had read."""
        try:
            return dict(json.loads(self.marker.read_text(encoding="utf-8"))["before"])
        except (OSError, ValueError, KeyError, TypeError):
            say("What was noted before cannot be read; use what you wrote down.")
            return {}

    def _switch_on(self, monitor: Monitor) -> None:
        monitor.factory_armed = True
        try:
            if not monitor.set_factory_mode(True):
                raise restore.Refused("the monitor did not enter factory mode")
        finally:
            monitor.factory_armed = False

    def switch_off(self, tries: int = 4) -> bool:
        """Factory mode off, over a new connection when the old one is gone. The command may be sent twice safely."""
        for attempt in range(tries):
            try:
                if self.monitor is None or attempt:
                    time.sleep(self.config.factory_delay if attempt else 0)
                    self.connect()
                self.monitor.factory_armed = True
                if self.monitor.set_factory_mode(False) is False:
                    return True
            except Exception as e:  # every kind of failure is a reason to try again
                say(f"Switching factory mode off, try {attempt + 1}: {type(e).__name__}")
            finally:
                if self.monitor is not None:
                    self.monitor.factory_armed = False
        return False

    def finish(self, before: dict[str, int]) -> bool:
        with readonly.undisturbed():
            if not self.switch_off():
                say(STILL_ON.format(label=self.folder.label, folder=self.option))
                return False
            if self.marker.exists():
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                self.marker.rename(self.marker.with_name(DONE.format(stamp)))
        say("\nFactory mode is off.\n" + PUT_BACK.format(hdr=_read(before.get("EA")), uniformity=_read(before.get("E4"))))
        return True

    @contextmanager
    def factory_mode(self, still_on: bool = False) -> Iterator[Monitor]:
        """Factory mode on, and off again on every way out. The marker file is there before the command is sent, so that
        a killed program or a power cut is noticed by the next run. `still_on`: a stopped restore left it on."""
        monitor = self.connect()
        if still_on:
            before = self.noted()
            monitor.read_eeprom(regions.BY_NAME["factory_bytes"].start, 1)  # GateClosed when it is off after all
        else:
            before = self.note()
            self.folder.create("settings")
            private.write_new(self.marker, (json.dumps({"before": before, "at": datetime.now(UTC).isoformat()})
                                            + "\n").encode())
        with readonly.signals_as_interrupt():
            try:
                if not still_on:
                    self._switch_on(monitor)
                yield monitor
            finally:
                if self.leave_on is None:
                    self.finish(before)
                else:
                    say(self.leave_on)


def _read(value: int | None) -> str:
    return "not read" if value is None else f"the computer read the value {value:#x} before"


def _check_marker(session: Session) -> None:
    if session.marker.exists():
        raise restore.Refused("an earlier run did not end cleanly.\n" + STILL_ON.format(label=session.folder.label,
                                                                                     folder=session.option))


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _full_backup(monitor: Monitor, folder: private.Folder) -> Path:
    folder.create("eeprom")
    out = folder.kind("eeprom") / _stamp()
    say(f"Reading {len(regions.REGIONS)} areas, each twice.")
    reading.backup_eeprom(monitor, out, folder.label)
    if found := stored.problems(out):
        raise BackupError(f"this is NOT a usable backup: {'; '.join(found)}. What was read is in {out}")
    return out


def backup_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool backup eeprom", description=__doc__ + "\n" + BEFORE, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    _common(p)
    p.add_argument("--factory-mode-off", action="store_true",
                   help="only switch factory mode off, after a run that was cut off")
    return p


def backup(argv: list[str], *, open_device=None, ask=_terminal, config: Config | None = None) -> int:
    args = backup_parser().parse_args(argv)
    return _guard(lambda: _backup(args, open_device or model.open_confirmed, ask, config or Config()))


def _backup(args, open_device, ask, config: Config) -> int:
    folder = private.of(args.unit, args.folder)
    health.check(folder)
    session = Session(folder, args.folder, open_device, config)
    try:
        if args.factory_mode_off:
            before = session.noted() if session.marker.exists() else {}
            return 0 if session.finish(before) else 1
        _check_marker(session)
        folder.create("eeprom")
        say(BEFORE + "\n\n" + "\n".join(stored.left_out()))
        if ask(f"\nType {PHRASE} to go on, anything else stops:").strip() != PHRASE:
            raise restore.Refused("not confirmed: nothing was sent to the monitor")
        with session.factory_mode() as monitor:
            out = _full_backup(monitor, folder)
        say(f"\nBackup complete: {out}\nIt is private: it holds data of this one monitor. Keep a second copy on another disk "
            "of yours, and do not share it.")
        return 0 if not session.marker.exists() else 1
    finally:
        session.close()


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--unit", required=True, help="your own label for the monitor, not its serial number")
    p.add_argument("--folder", type=Path, help=f"where the private folders are (default {private.DEFAULT}, or ${private.ENV})")


def sentence(names: list[str]) -> str:
    return (f"I am writing {', '.join(names)} with a function that was never tried on a monitor, and I accept that the "
            "factory calibration may be lost for good and that the monitor may never start again")


def restore_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool restore eeprom", description=UNTESTED, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    _common(p)
    p.add_argument("--from", dest="source", type=Path, required=True, help="the EEPROM backup folder of this same monitor")
    p.add_argument("--region", action="append", default=[], choices=RESTORABLE,
                   help=f"what to write back; repeatable. Default: {DEFAULT_REGION} only")
    p.add_argument("--write", action="store_true", help="really write. Without it only the files are checked")
    p.add_argument(OVERRIDE, dest="accepted", action="store_true",
                   help="needed with --write: you know that this was never tried on a monitor")
    p.add_argument("--continue", dest="going_on", action="store_true",
                   help="go on after a restore that stopped in the middle and left factory mode on")
    return p


def put_back(argv: list[str], *, open_device=None, ask=_terminal, config: Config | None = None) -> int:
    args = restore_parser().parse_args(argv)
    return _guard(lambda: _put_back(args, open_device or model.open_confirmed, ask, config or Config()))


def _put_back(args, open_device, ask, config: Config) -> int:
    names = [n for n in RESTORABLE if n in (args.region or [DEFAULT_REGION])]
    if DEFAULT_REGION in names:  # the harmless one first
        names.remove(DEFAULT_REGION)
        names.insert(0, DEFAULT_REGION)
    say(UNTESTED + "\n")
    folder = private.of(args.unit, args.folder)
    saved = stored.load(args.source)
    if saved.manifest.label != folder.label:
        raise restore.Refused(f"the backup is of the monitor {saved.manifest.label!r}, not {folder.label!r}" if
                              saved.manifest.label else "the backup does not say which monitor it is of: make a new one "
                              "with `fwtool backup eeprom`")
    restore.load_wanted(saved, restore.select_regions(names), edid=False)
    say("The backup is complete and unchanged. Would be written, one after the other, only the bytes that differ:")
    for name in names:
        say(f"  {name}: {regions.BY_NAME[name].why}, {regions.BY_NAME[name].length} bytes")
    if not args.write:
        say("\nDry run: nothing was opened or sent.")
        return 0
    if not args.accepted:
        raise restore.Refused(f"--write also needs {OVERRIDE}. No setting or file can stand in for it")
    health.check(folder)
    session = Session(folder, args.folder, open_device, config)
    if not args.going_on:
        _check_marker(session)
        say("\n" + BEFORE)
    elif not session.marker.exists():
        raise restore.Refused("--continue is for a restore that stopped in the middle: there is none")
    wanted = sentence(names)
    if ask(f"\nTo go on, type this sentence exactly (anything else stops):\n{wanted}").strip() != wanted:
        raise restore.Refused("that is not the sentence: nothing was sent to the monitor")
    try:
        with session.factory_mode(still_on=args.going_on) as monitor:
            fresh = _full_backup(monitor, folder)
            say(f"What the monitor holds now is saved in {fresh}")
            _write_regions(session, monitor, saved, names, folder, fresh, ask)
        return 0
    finally:
        session.close()


def _write_regions(session: Session, monitor: Monitor, saved, names: list[str], folder: private.Folder, fresh: Path,
                   ask) -> None:
    done: list[str] = []
    for name in names:
        plan = restore.make_plan(monitor, saved, [name])
        restore.show(plan)
        if not plan.changes:
            done.append(f"{name} (already equal)")
            continue
        out = folder.kind("eeprom") / f"{_stamp()}-restore-{name}"
        try:
            restore.apply(monitor, plan, out, ask)
        except BaseException:
            if out.exists():  # made just before the first write
                session.leave_on = _stopped(session, name, names, done, fresh)
            elif any("equal" not in d for d in done):
                session.leave_on = _written(session, done)
            raise
        done.append(name)
    if any("equal" not in d for d in done):
        session.leave_on = _written(session, done)
    else:
        say("The monitor already holds what the backup holds. Nothing was written.")


def _written(session: Session, done: list[str]) -> str:
    """Factory mode stays on: leaving it makes the running firmware store settings, and it still has the old ones."""
    return (f"\nWritten and read back: {', '.join(done)}.\nThe running firmware does not know the new contents yet, and it "
            "stores settings when factory mode ends. So factory mode is STILL ON, on purpose. Do not touch the buttons. Now:\n"
            f"  1. {power.UNPLUG}.\n  2. When there is a picture: fwtool backup eeprom --unit {session.folder.label}"
            f"{session.option} --factory-mode-off\n"
            "This order was never tried on a monitor.")


def _stopped(session: Session, name: str, names: list[str], done: list[str], fresh: Path) -> str:
    left = names[names.index(name) + 1 :]
    return ("\nSTOPPED IN THE MIDDLE OF A WRITE. The state of the monitor:\n"
            f"  written and read back      {', '.join(done) or 'nothing'}\n"
            f"  PARTLY written, or wrong   {name}\n"
            f"  not touched                {', '.join(left) or 'nothing else'}\n"
            f"  contents from just before  {fresh}\n"
            "Do NOT take the power away and do not touch the buttons: the monitor still runs, and it may not start again with "
            "what is stored now. Factory mode is STILL ON, which is needed to go on. Run the same command again with --continue, or "
            f"put the contents from just before back: the same command with --continue and --from {fresh}")


def _guard(action: Callable[[], int]) -> int:
    from .logs import configure

    configure()
    try:
        return action()
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except FAILURES as e:
        what = "the monitor is not in factory mode (any more)" if isinstance(e, GateClosed) else str(e) or type(e).__name__
        print(f"Stopped: {what}", file=sys.stderr)
        return 1
