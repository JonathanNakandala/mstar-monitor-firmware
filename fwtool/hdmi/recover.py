"""`fwtool hdmi recover`: put a known-good image of THIS monitor back over HDMI, from a Linux computer. Only the sectors that
differ are written.

    python3 fwtool hdmi recover GOOD.bin --chip-read DAMAGED.bin   # plan from two files, opens no device
    sudo python3 fwtool hdmi recover GOOD.bin                      # read the monitor, show the plan
    sudo python3 fwtool hdmi recover GOOD.bin --write --held       # write it

NEVER SHOWN on a monitor that does not start. On a working monitor it wrote one unused sector and put it back.
GOOD.bin is a whole 16 MiB read of this monitor. Start with the monitor's mains out: the tool asks until the flash answers,
then you plug mains in. --held skips that wait, for a monitor that an earlier run left in programming mode. The monitor is
reset only after the whole chip equals GOOD.bin. Standard library only; `hdmi bundle` copies the files needed.
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

from . import linux_i2c as ddc
from . import recover_core as core
from . import recover_reuse as reuse
from .. import guard, power, private
from ..flash import FlashError
from .recover_flash import LinuxBus, RecoveryFlash

LEFT_AS_IS = """
The monitor was NOT reset and the chip may not hold the image.
  * Do not reset it. Do not run `fwtool hdmi reset`. Leave the HDMI cable and mains in.
  * Run the same command again with --held added: it continues where this stopped.
  * If nothing answers any more: only the mains cable comes out (HDMI stays in), wait 30 seconds, run the command
    without --held, and plug the mains in when asked."""


SILENT_TRIES = 5  # one lost answer of a running monitor is not a silence


class Stop(Exception):
    pass


def wait_for_monitor(bus, say, *, held: bool, clock=time.monotonic, sleep=time.sleep,
                     timeout: float = 300.0) -> None:
    """Return once the flash answers. Unless `held`, the first answer must come after a silence:
    a flash that answers at once belongs to a monitor that is running (no halt exists on this route)."""
    start, silent = clock(), 0
    if not held:
        say("Remove the monitor's mains (HDMI stays in). Asking now; plug mains in when you like.")
    while clock() - start < timeout:
        try:
            identity = ddc.read_id(bus, sleep=sleep)
        except OSError:
            identity = None
        if identity == ddc.EXPECTED_ID:
            if held or silent >= SILENT_TRIES:
                say("The flash answers.")
                return
            raise Stop("the flash answered at once: the monitor is running, or an earlier run left it in "
                       "ISP mode.\nIf it is held from an earlier run, add --held. If it is running, this "
                       "tool is not for it (nothing was erased or written; `fwtool hdmi reset` "
                       "releases it)")
        silent += 1
        sleep(0.1)
    raise Stop("no answer from the flash. Check the HDMI cable and input; remove mains and try again")


def offline(target: bytes, chip_path: Path, say) -> int:
    chip = chip_path.read_bytes()
    if len(chip) != len(target):
        raise Stop(f"{chip_path} is not a whole 16 MiB read")
    recovery = core.Recovery(None, target, core.State(None, target), say)
    recovery.chip[:] = chip
    found = recovery.differing(core.changed_sectors(target, chip))
    if not found:
        say("The read equals the image: nothing to write.")
        return 0
    recovery.show(recovery.plan(found))
    say("Nothing was opened or written.")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool hdmi recover", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("target", type=Path, help="known-good whole flash image of this monitor")
    p.add_argument("--write", action="store_true", help="erase and program; without it, only read")
    p.add_argument("--held", action="store_true", help="the monitor is already in ISP mode")
    p.add_argument("--chip-read", type=Path, help="a whole read of the damaged chip, to plan from")
    p.add_argument("--journal", type=Path,
                   help="journal.json of the fwtool session that was interrupted: write again what it was writing")
    p.add_argument("--state", type=Path, help="progress file (default: TARGET.recover.json)")
    p.add_argument("--bus", help="/dev/i2c-N, if the monitor's EDID cannot be read")
    p.add_argument("--chunk", type=int, default=4096, help="bytes per read; lower if reads fail")
    p.add_argument("--link-frames", type=int, default=1000, help="link check before the first erase")
    p.add_argument("--no-reset", action="store_true", help="leave ISP mode on after success")
    return p


def open_bus(args, say):
    if args.bus:
        say(f"Using {args.bus} as told; the monitor's EDID is not checked.")
        return ddc.I2cDev(args.bus)
    path, device = ddc.find_bus(ddc.ddc_buses())
    say(f"Monitor found on {path}.")
    return device


def online(args, target: bytes, say, device, *, sleep=time.sleep) -> int:
    state = core.State(args.state or args.target.with_name(args.target.name + ".recover.json"), target)
    if not args.held:
        state.verified = set()  # the monitor restarted since: read everything again
    hint: tuple[int, ...] = ()
    if args.chip_read:
        chip = args.chip_read.read_bytes()
        if len(chip) != len(target):
            raise Stop(f"{args.chip_read} is not a whole 16 MiB read")
        hint = core.changed_sectors(target, core.forgive_padding(chip, target))
    wait_for_monitor(device, say, held=args.held, sleep=sleep)
    flash = RecoveryFlash(LinuxBus(device), chunk=args.chunk, sleep=sleep)
    flash.prepare_write()  # enters ISP; halts nothing (halt_cores is off)
    recovery = core.Recovery(flash, target, state, say, link_frames=args.link_frames)
    try:
        if state.baseline and (reason := guard.other_monitor(flash.read, target)):
            raise core.Refused(reason)  # an earlier run's strays may be put back, but only on the same monitor
        if args.journal:
            recovery.owe(args.journal)
        if args.write:
            recovery.run(hint=hint)
        elif (plan := recovery.look(hint=hint)) is None or plan:
            what = "To write this plan" if plan else "Nothing read so far differs. To read all of it"
            say("Nothing was erased or written. No reset sent: the monitor stays in ISP mode.")
            say(f"{what}, run again with --write --held.")
            return 2
    except BaseException:
        try:
            flash.recover()  # close the command and drop write enable; never a reset
        except (FlashError, OSError):
            pass
        raise
    say("The whole chip equals the image.")
    state.verified, state.baseline = set(), False
    state.save()
    if not args.write or args.no_reset:
        say("No reset sent. `fwtool hdmi reset --no-write-is-unfinished` restarts the monitor.")
        return 0
    try:
        flash.reset()
    except OSError:
        say("The reset was not acknowledged. The chip is good. " + power.UNPLUG + ".")
        return 1
    say("Reset sent. Watch for the picture; if the monitor stays dark: " + power.UNPLUG + ".")
    return 0


def main(argv: list[str] | None = None, *, device=None, sleep=time.sleep) -> int:
    args = parser().parse_args(argv)
    lines: list = []

    def say(text: str) -> None:
        try:
            print(text, flush=True)
        except OSError:  # the terminal is gone; the write goes on
            pass
        for log in lines:
            log.write(f"{time.strftime('%H:%M:%S')} {text}\n")
            log.flush()

    reuse.PrintLog.sink = staticmethod(say)
    began = False
    try:
        target = args.target.read_bytes()
        core.check_target(target)
        if args.chip_read and not args.write and device is None:
            return offline(target, args.chip_read, say)
        if device is None and (reason := private.place_problem(args.state or args.target)):
            raise Stop(f"the image and its progress file hold private data: {reason}")
        if args.write:
            state = args.state or args.target.with_name(args.target.name + ".recover.json")
            lines.append(open(state.with_name(state.name + ".log"), "a"))  # noqa: SIM115
            if hasattr(signal, "SIGHUP"):
                signal.signal(signal.SIGHUP, signal.SIG_IGN)  # a dropped ssh must not cut a sector
        device = device or open_bus(args, say)
        began = True
        return online(args, target, say, device, sleep=sleep)
    except KeyboardInterrupt:
        say("Interrupted." + (LEFT_AS_IS if began else ""))
        return 130
    except Stop as error:  # before anything was erased
        say(f"Stopped: {error}")
        return 1
    except core.Refused as error:
        say(f"Stopped: {error}" + (LEFT_AS_IS if began else ""))
        return 1
    except (core.WriteFailed, FlashError, OSError, ValueError) as error:
        say(f"Failed: {error}" + (LEFT_AS_IS if began else ""))
        return 1
    finally:
        for log in lines:
            log.close()


if __name__ == "__main__":
    sys.exit(main())
