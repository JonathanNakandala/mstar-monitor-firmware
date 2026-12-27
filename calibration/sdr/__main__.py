"""Calibrate the CAL1 or CAL2 preset of a Dell UP2718Q with a colorimeter. SDR only; works with Dell's firmware.

Without --execute every command is a dry run: nothing is opened, sent or measured.

  python -m sdr simulate                                     the whole procedure on a monitor that does not exist
  python -m sdr status --execute                             what the monitor shows now
  python -m sdr meter-test --ccss M.ccss --execute           meter and patch window only
  python -m sdr verify --ccss M.ccss --execute               measure the picture as it is
  python -m sdr backup --slot 1 --unit LABEL --eeprom-backup E --execute
  python -m sdr inspect --backup B                           say what a backup holds; files only
  python -m sdr calibrate --slot 1 --unit LABEL --backup B --ccss M.ccss --execute --write
                                                             measure, load and check; nothing is saved
  python -m sdr calibrate ... --eeprom-backup E --execute --write --save
                                                             the same, then save into the slot (EEPROM)
  python -m sdr discard --slot 1 --unit LABEL --execute      drop a preview that was not saved
  python -m sdr restore --slot 1 --unit LABEL --eeprom-backup E --execute --write --save
                                                             put the old calibration back (EEPROM)

E is a backup made with `fwtool backup eeprom`, B a folder that `backup` made. AS IS, at your own risk: a wrong or interrupted
save can lose the calibration in that slot. The guide is docs/tools/sdr-calibration.md.
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import measure
from fwtool import health, model, private, usb_bridge
from fwtool.eeprom import logs
from fwtool.eeprom.cli import ON as FACTORY_MODE_MARKER

from . import describe, fit, interpret, score, slots, workflow
from .checks import measure_with_drift
from .meter import ArgyllMeter, MetalMeter, MeterError, monitor_number, step_test
from .monitor import BadReply, HidTransport, Monitor, Refused
from .targets import PRIMARIES, Target

ARGYLL = measure.SPOTREAD.parent
METERED = ("meter-test", "verify", "calibrate")
SLOTTED = ("backup", "calibrate", "restore", "discard")
WRITING = ("calibrate", "restore")
STATUS = (("brightness", 0x10), ("contrast", 0x12), ("colour space", 0xF0), ("preset", 0xE2), ("Smart HDR", 0xEA),
          ("firmware", 0xC9))
WOULD = {
    "status": "read six settings, and when each slot was calibrated",
    "meter-test": "show patches and read them; the monitor gets no message",
    "verify": "show 50 colours and read them; the monitor gets no message",
    "backup": "select the other CAL preset and then this one (the monitor remembers the choice), read the slot twice, and write "
              "the backup into your private folder",
    "calibrate": "ask you to type WRITE CALn, then change the picture in the monitor's working memory and measure it",
    "restore": "ask you to type WRITE CALn, load the old calibration, ask for SAVE CALn, and overwrite the slot in the settings "
               "memory (EEPROM)",
    "discard": "select the other CAL preset and then this one, so that the monitor loads what is stored",
}


def xy(text: str) -> tuple[float, float]:
    x, y = (float(v) for v in text.split(","))
    return x, y


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m sdr", description=__doc__, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["simulate", *WOULD, "inspect"])
    p.add_argument("--slot", type=int, choices=[1, 2], help="CAL1 or CAL2")
    go = p.add_argument_group("doing it for real")
    go.add_argument("--execute", action="store_true", help="open the monitor or the meter")
    go.add_argument("--write", action="store_true", help="allow changes to the working memory (also asks for typing)")
    go.add_argument("--save", action="store_true", help="also save into the settings memory (also asks for typing)")
    go.add_argument("--unit", help="your own label for the monitor, the one used with fwtool; not its serial number")
    go.add_argument("--folder", type=Path, help=f"where the private folders are (default {private.DEFAULT}, or ${private.ENV})")
    go.add_argument("--osd", action="store_true", help="you select CAL1 and CAL2 in the menu when asked, instead of by message")
    b = p.add_argument_group("backups")
    b.add_argument("--backup", type=Path, help="the slot backup, a folder made by `backup`")
    b.add_argument("--eeprom-backup", type=Path, help="the folder made by `fwtool backup eeprom`; needed for every save")
    b.add_argument("--accept-partial-backup", action="store_true", help="preview although the slot backup has no stored record")
    b.add_argument("--accept-inexact-restore", action="store_true",
                   help="save although a stage is switched off in the old slot, which no message can put back")
    known = b.add_mutually_exclusive_group()
    known.add_argument("--no-previous-calibration", action="store_true", help="backup without --eeprom-backup: the slot is empty")
    known.add_argument("--slot-is-calibrated", action="store_true",
                       help="backup without --eeprom-backup: the slot is in use although it reads like the other one")
    t = p.add_argument_group("target")
    t.add_argument("--target", choices=sorted(PRIMARIES), default="display-p3")
    t.add_argument("--luminance", type=float, default=210.0, help="white in cd/m2 (default 210)")
    t.add_argument("--white", type=xy, metavar="x,y", help="white point; inspect: the panel's own")
    t.add_argument("--curve", help="srgb, or a power such as 2.2")
    t.add_argument("--primaries", type=xy, nargs=3, metavar="x,y", help="red, green, blue; inspect: the panel's own")
    t.add_argument("--mode", choices=fit.MODES, default="encoded", help="how the final table is indexed")
    t.add_argument("--rounds", type=int, default=2, help="grey correction rounds")
    t.add_argument("--keep-brightness", action="store_true", help="do not change brightness to reach --luminance")
    t.add_argument("--accept-errors", action="store_true", help="save although the check is outside the limits")
    t.add_argument("--strict", action="store_true", help="tighter limits: average delta E 2000 1.0, worst grey 2.0")
    m = p.add_argument_group("meter")
    m.add_argument("--ccss", type=Path, help="the meter's correction file for this kind of screen")
    m.add_argument("--no-correction", action="store_true", help="measure without a correction file")
    m.add_argument("--patches", choices=["10bit", "8bit"], default="10bit", help="10bit: patch.swift, a Mac; 8bit: dispread")
    m.add_argument("--window", type=float, default=10, help="10bit: patch size, %% of the screen")
    m.add_argument("--settle", type=float, default=1.0, help="10bit: wait before each reading, s")
    m.add_argument("--display", type=int, help="8bit: dispread's number of the screen (default: the one named UP2718Q)")
    i = p.add_argument_group("inspect")
    i.add_argument("--edid", type=Path, help="the panel as the monitor declares it: a 128-byte EDID block (`mstarfw edid dump`)")
    i.add_argument("--csv", type=Path, metavar="DIR", help="write the tables as CSV files")
    i.add_argument("--plot", type=Path, metavar="FILE.svg", help="draw the curves")
    return p


def typed(prompt: str) -> str:
    """An answer from a person. A script cannot confirm."""
    if not sys.stdin.isatty():
        raise Refused("the answers are typed at a terminal; standard input is not one")
    return input(prompt)


# -- commands without a monitor -----------------------------------------------------------------

def simulate(slot: int, target: Target, args) -> int:
    from .sim import SimMeter, SimMonitor, made_up_record, write_eeprom_backup

    sim = SimMonitor()
    sim.slots[slot] = made_up_record()
    before = bytes(sim.slots[slot])
    monitor = Monitor(sim, delay=0, select_by_message=True)

    def ask(prompt: str) -> str:
        print("[simulated] " + prompt)
        return prompt.split("Type ")[1].split(" to ")[0]

    with tempfile.TemporaryDirectory() as tmp:
        eeprom = write_eeprom_backup(Path(tmp).resolve() / "eeprom", sim, "simulated")
        record = slots.record_from_eeprom(eeprom, slot, "simulated")
        old = slots.backup(monitor, slot, Path(tmp).resolve() / "slot", ask, record)
        result = workflow.calibrate(monitor, SimMeter(sim), slot, target, old, ask, mode=args.mode, rounds=args.rounds,
                                    strict=args.strict, save=True, eeprom_record=record)
        print(f"simulated: CAL{slot} saved, average error {result['mean_de2000']:.2f}, worst grey {result['grey_max_de2000']:.2f}")
        workflow.restore(monitor, slot, record, ask)
    back = bytes(sim.slots[slot]) == before
    print(f"simulated: old calibration restored, {'every byte as before' if back else 'NOT as before'}")
    return 0 if back else 1


def panel_of(args) -> interpret.Panel:
    if args.edid:
        return interpret.panel_from_edid(args.edid)
    if args.primaries and args.white:
        return interpret.Panel(primaries=tuple(args.primaries), white=args.white, source="given on the command line")
    raise Refused("say what the panel shows by itself: --edid FILE, or --primaries and --white")


def inspect(args) -> int:
    panel = panel_of(args)
    if args.backup:
        slot = interpret.load_backup_dir(args.backup)
        if args.eeprom_backup:
            slot = interpret.merge(slot, interpret.load_eeprom(args.eeprom_backup, slot.slot))
    elif args.eeprom_backup and args.slot:
        slot = interpret.load_eeprom(args.eeprom_backup, args.slot)
    else:
        raise Refused("give --backup, or --eeprom-backup and --slot")
    print(describe.render(slot, interpret.analyse(slot, panel)))
    if args.csv:
        describe.write_csv(slot, private.make(args.csv))
    if args.plot:
        private.check_place(args.plot.parent)
        describe.write_svg(slot, args.plot)
    return 0


# -- commands with a meter ----------------------------------------------------------------------

def meter_of(args):
    ccss = None if args.no_correction else args.ccss
    print(f"meter correction: {ccss or 'none'}; patches: {args.patches}")
    if args.patches == "10bit":
        return MetalMeter(ccss, args.window, args.settle)
    return ArgyllMeter(ARGYLL, ccss, args.display or monitor_number(ARGYLL))


def meter_test(meter) -> int:
    print(meter.measure([(1, 1, 1), (1, 0, 0), (0, 0, 0)]))
    print("measuring grey steps of one 10-bit code (a few minutes)")
    result = step_test(meter)
    print(json.dumps(result, indent=2))
    print(f"finest steps seen on the screen: {result['verdict']}")
    return 0


def verify(meter, target: Target, strict: bool) -> int:
    checks = score.verification_patches()
    xyz, drift = measure_with_drift(meter, checks)
    result = score.report(checks, xyz, target, target.luminance)
    result.update(drift=drift, strict=strict, within_limits=score.acceptable(result, strict))
    print(json.dumps(result, indent=2))
    return 0


# -- commands with the monitor ------------------------------------------------------------------

def private_folder(args) -> private.Folder:
    """The monitor's private folder, after a look whether something there forbids touching the monitor now."""
    folder = private.of(args.unit, args.folder)
    health.check(folder)
    if (folder.kind("settings") / FACTORY_MODE_MARKER).exists():
        raise Refused("factory mode may still be on after `fwtool backup eeprom` or `restore eeprom`: end that first")
    return folder


def with_monitor(args, target: Target, meter, ask) -> int:
    folder = record = old = None
    if args.command in SLOTTED:  # every check of files comes before the monitor is opened
        folder = private_folder(args)
        if args.eeprom_backup:
            record = slots.record_from_eeprom(args.eeprom_backup, args.slot, folder.label)
    if args.command == "calibrate":
        old = slots.load_backup(args.backup, args.slot)
        if args.save:
            workflow.check_way_back(old, record, args.accept_inexact_restore, log=lambda _: None)
    if args.command == "restore":
        slots.restore_plan(record)
    transport = HidTransport()
    try:
        monitor = Monitor(transport, select_by_message=not args.osd)
        if args.command == "status":
            for name, code in STATUS:
                print(f"{name}: {monitor.vcp(code):#06x}")
            print(f"selected CAL slot: {monitor.preset_slot()}")
            for slot in (1, 2):
                print(f"CAL{slot} calibrated: {interpret.date_from_reply(monitor.date_record(slot)).text}")
        elif args.command == "discard":
            slots.reload_slot(monitor, args.slot, ask)
            print(f"CAL{args.slot} is as stored in the monitor")
        elif args.command == "backup":
            out = folder.create("settings") / f"{datetime.now():%Y%m%d-%H%M%S}-cal{args.slot}"
            slots.backup(monitor, args.slot, out, ask, record, args.no_previous_calibration, args.slot_is_calibrated)
            print(f"backup: {out}")
        elif args.command == "calibrate":
            result = workflow.calibrate(
                monitor, meter, args.slot, target, old, ask, mode=args.mode, rounds=args.rounds, save=args.save,
                eeprom_record=record, accept_errors=args.accept_errors, accept_partial_backup=args.accept_partial_backup,
                accept_inexact_restore=args.accept_inexact_restore, strict=args.strict,
                set_brightness=not args.keep_brightness)
            private.write_new(args.backup / f"result-{datetime.now():%Y%m%d-%H%M%S-%f}.json",
                              (json.dumps(result, indent=2) + "\n").encode())
        else:
            workflow.restore(monitor, args.slot, record, ask)
            print(f"CAL{args.slot} is restored and was read back")
    finally:
        transport.close()
    return 0


def missing(args) -> str | None:
    """What the command line lacks."""
    if args.command in SLOTTED and args.slot is None:
        return "--slot is required"
    if args.command == "calibrate" and args.backup is None:
        return "--backup is required: run the backup command first"
    if (args.command == "restore" or args.save) and args.eeprom_backup is None:
        return "a save needs --eeprom-backup, made with `fwtool backup eeprom`"
    if args.save and args.command not in WRITING:
        return "--save is for calibrate and restore"
    return None


def missing_for_real(args) -> str | None:
    if args.command in SLOTTED and args.unit is None:
        return "--unit is required: the label of the monitor's private folder"
    if args.command in WRITING and not args.write:
        return "this command changes the monitor; it also needs --write"
    if args.command == "restore" and not args.save:
        return "restore writes the settings memory (EEPROM); it also needs --save"
    if args.command in METERED and args.ccss is None and not args.no_correction:
        return "give --ccss, or --no-correction to measure without a correction file"
    return None


def main(argv=None, ask=typed) -> int:
    args = parser().parse_args(argv)
    target = Target.named(args.target, args.luminance, args.white, args.curve,
                          tuple(args.primaries) if args.primaries else None)
    if problem := missing(args):
        print(problem)
        return 2
    meter = None
    try:
        if args.command == "simulate":
            return simulate(args.slot or 1, target, args)
        if args.command == "inspect":
            return inspect(args)
        if not args.execute:
            print(f"DRY RUN: nothing is opened, sent or measured. With --execute, `{args.command}` would "
                  f"{WOULD[args.command].replace('CALn', f'CAL{args.slot}')}.")
            if args.command == "calibrate":
                print("After the check it would ask for SAVE CAL{0} and overwrite CAL{0} in the settings memory (EEPROM).".format(args.slot)
                      if args.save else "It would save nothing: that needs --save.")
                print(f"target: {args.target}, white {args.luminance:g} cd/m2, mode {args.mode}")
            if args.command in WRITING:
                print("It also needs --write.")
            return 0
        if problem := missing_for_real(args):
            print(problem)
            return 2
        if args.command in METERED:
            meter = meter_of(args)
        if args.command == "meter-test":
            return meter_test(meter)
        if args.command == "verify":
            return verify(meter, target, args.strict)
        return with_monitor(args, target, meter, ask)
    except Refused as e:
        print(f"REFUSED: {e}")
        return 1
    except (BadReply, MeterError, ValueError, TimeoutError, OSError, private.PlaceRefused, health.Unfinished,
            model.OtherMonitor, usb_bridge.NotOneMonitor) as e:
        print(f"STOPPED: {e}")
        return 1
    except KeyboardInterrupt:
        print("Interrupted.")
        return 130
    finally:
        if hasattr(meter, "close"):
            meter.close()


if __name__ == "__main__":
    os.umask(0o077)  # what comes from one monitor is private
    logs.configure()
    sys.exit(main())
