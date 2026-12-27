"""`fwtool status`, `fwtool identify`, `fwtool wake`: look at the connected monitor. None of them writes the flash.

  fwtool identify                      ask the monitor which one it is. The picture stays; nothing changes
  fwtool status --unit LABEL           read what is installed on it: start-up check, loader, menu manager, both menu
                                       copies, calibration, and whether they fit. About a minute and a half; the picture
                                       goes and the monitor restarts at the end
  fwtool status --image FILE           the same for a file. Opens no device
  fwtool wake --unit LABEL             take a healthy monitor out of programming mode, in which it looks dead

`wake` is for a dark monitor after a program was stopped while reading. It is refused while a write may be unfinished,
and when the flash would not start the monitor. After a finished write it is not needed: take the power away instead.
"""

import argparse
import sys
import time
from pathlib import Path

from . import backup, flashcopy, health, installed, model, power, private, readonly, usb_bridge


def say(text: str) -> None:
    print(text, flush=True)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool", description=__doc__, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["status", "identify", "wake"], help="what to do; see above")
    p.add_argument("--image", type=Path, help="status: a whole flash image to look at, instead of the monitor")
    p.add_argument("--unit", help="status without --image, and wake: your own label for the monitor, not its serial number")
    p.add_argument("--folder", type=Path, help=f"where the private folders are (default {private.DEFAULT}, or ${private.ENV})")
    p.add_argument("--simulate", type=Path, help="use a simulated monitor that holds this file; it is not changed")
    return p


def _simulated(path: Path):
    from .fake import FakeBridge, SimMonitor

    return SimMonitor(FakeBridge(path.read_bytes()))


def identify(args) -> int:
    device = _simulated(args.simulate) if args.simulate else usb_bridge.open_device()
    try:
        seen, problem = model.look(device, sleep=(lambda _s: None) if args.simulate else time.sleep)
    finally:
        device.close()
    say("One monitor hub is connected. Only read-only questions were sent.")
    for line in seen:
        say(f"  {line}")
    if problem:
        say(f"NOT confirmed: {problem}.\nEvery command that changes the monitor refuses it.")
        return 1
    say(f"This is a {model.NAME} with firmware {model.FIRMWARE}.")
    return 0


def status(args) -> int:
    if args.image:
        found = installed.of_file(args.image)
    else:
        if not args.unit:
            raise flashcopy.BackupFailed("give --unit LABEL for the connected monitor (reading restarts it, so its records "
                                         "are looked at first), or --image FILE")
        health.check(private.of(args.unit, args.folder))
        say("Reading, about a minute and a half. The picture goes and the monitor restarts at the end.")
        with readonly.connected(args.simulate) as reading:
            image = installed.read_parts(reading.read)
            backup._hold_if_dead(reading, image)
            found = installed.describe(image)
    say(installed.report(found))
    return 0 if found.known and not found.problems else 1


NOT_LOOKED = "its flash was not looked at, or is not that of a healthy UP2718Q"


def wake(args) -> int:
    folder = private.of(args.unit, args.folder)
    health.check(folder)
    quiet = (lambda _s: None) if args.simulate else time.sleep
    device = _simulated(args.simulate) if args.simulate else usb_bridge.open_device()
    if args.simulate:
        device.bridge.in_isp = True
    try:
        answers = model.answers(device, sleep=quiet)
    except BaseException:
        device.close()
        raise
    if answers:
        device.close()
        say("The monitor answers questions, so it is running and not in programming mode. Nothing to do. If the screen is "
            "dark, check its input and the cable.")
        return 0
    reopen = None if args.simulate else usb_bridge.open_device
    with readonly.session(device, hold=NOT_LOOKED, reopen=reopen, sleep=quiet,
                          read_timeout_ms=5 if args.simulate else 3000) as reading:
        found = installed.describe(installed.read_parts(reading.read))
        if not found.known or not found.starts:
            say(installed.report(found))
            raise flashcopy.BackupFailed("the monitor was not restarted, because its flash does not look able to start it. "
                                         "Leave the power on and read docs/recovery.md")
        reading.hold = None
    say("The flash is sound and the restart was sent. The picture should come back within half a minute. If it does not: "
        + power.STAYS_DARK)
    return 0


def run(argv: list[str]) -> int:
    p = parser()
    args = p.parse_args(argv)
    if args.command == "wake" and not args.unit:
        p.error("wake needs --unit: the records of this monitor say whether a write is unfinished")
    if args.image and (args.command != "status" or args.simulate):
        p.error("--image belongs to status, and goes without --simulate")
    try:
        return {"status": status, "identify": identify, "wake": wake}[args.command](args)
    except backup.REFUSALS as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except (OSError, TimeoutError, RuntimeError) as e:
        print(f"Failed: {e}. Nothing was written to the monitor.", file=sys.stderr)
        return 2
