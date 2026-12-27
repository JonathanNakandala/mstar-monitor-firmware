"""`fwtool backup ...`: keep what the monitor holds, in your private folder. None of these writes the flash.

  fwtool backup flash --unit LABEL              the whole flash chip over USB, read twice (about 20 minutes)
  fwtool backup eeprom --unit LABEL             the settings memory, guided (about 15 minutes; it changes settings)
  fwtool backup verify DIR [--compare-chip --unit LABEL]
                                                is this backup complete and unchanged? Files only; --compare-chip also
                                                reads the connected monitor and compares
  fwtool backup info DIR                        what it is a backup of. Shows nothing that belongs to your monitor
  fwtool backup copy-records OLD --unit LABEL   copy an existing record folder into the private folder. OLD stays

`backup flash` puts the monitor in programming mode: the picture goes, and when it ends, also after an error or Ctrl-C,
the monitor restarts. It is refused while a write to this monitor may be unfinished. Over HDMI, from a Linux computer:
`fwtool hdmi backup`. Every backup goes into a new folder and nothing is ever written over.
"""

import argparse
import sys
from pathlib import Path

from . import flashcopy, health, inputs, layout, model, private, readonly, usb_bridge
from .eeprom.manifest import MANIFEST as EEPROM_MANIFEST

CHUNK = 0x10000
REFUSALS = (flashcopy.BackupFailed, health.Unfinished, inputs.NotForFlash, model.OtherMonitor, private.PlaceRefused,
            readonly.NotReadable, usb_bridge.NotOneMonitor)


def say(text: str) -> None:
    print(text, flush=True)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool backup", description=__doc__, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    verbs = p.add_subparsers(dest="verb", required=True, metavar="flash|eeprom|verify|info|copy-records")

    def unit(q, required: bool = True):
        q.add_argument("--unit", required=required, help="your own label for the monitor, not its serial number")
        q.add_argument("--folder", type=Path, help=f"where the private folders are (default {private.DEFAULT}, or "
                                                   f"${private.ENV})")
        q.add_argument("--simulate", type=Path, help="use a simulated monitor that holds this file; it is not changed")

    flash = verbs.add_parser("flash", help="read the whole flash chip twice")
    unit(flash)
    eeprom = verbs.add_parser("eeprom", help="the settings memory, guided", add_help=False)
    eeprom.set_defaults(rest=True)
    verify = verbs.add_parser("verify", help="check a backup")
    verify.add_argument("directory", type=Path, help="the backup folder")
    verify.add_argument("--compare-chip", action="store_true",
                        help="flash backups: also read the connected monitor's chip and compare. It restarts afterwards")
    unit(verify, required=False)
    info = verbs.add_parser("info", help="describe a backup")
    info.add_argument("directory", type=Path, help="the backup folder")
    copy = verbs.add_parser("copy-records", help="take over an existing record folder")
    copy.add_argument("source", type=Path, help="the old record folder; it is not changed")
    unit(copy)
    return p


def _hold_if_dead(reading: readonly.Reading, image: bytes) -> None:
    if why := flashcopy.start_problem(image):
        reading.hold = (f"its flash would not start it again ({why}). Leave the power and the cables as they are, and read "
                        "docs/recovery.md")


def backup_flash(args) -> int:
    folder = private.of(args.unit, args.folder)
    health.check(folder)
    folder.create("flash")  # refuse a bad place now, not after the monitor went dark
    say("Reading the whole flash chip twice, about 20 minutes. The picture goes while this runs; the monitor restarts at "
        "the end. Do not take its power away.")
    with readonly.connected(args.simulate) as reading:
        out = flashcopy.take(folder, reading.read, route="simulated" if args.simulate else "usb", chunk=CHUNK,
                             chip_id=layout.JEDEC_ID.hex(), say=say, on_read=lambda image: _hold_if_dead(reading, image))
    say(f"\nBackup complete: {out}\n{flashcopy.KEEP_PRIVATE}")
    if not args.simulate:
        folder_option = f" --folder '{args.folder}'" if args.folder else ""
        say("To enter it in the records of this monitor (without --append it only checks):\n"
            f"  fwtool record two-reads --unit {folder.label}{folder_option} --jedec {layout.JEDEC_ID.hex()} "
            f"--dump '{out / flashcopy.READS[0]}' --dump '{out / flashcopy.READS[1]}' --outcome pass --append")
    return 0


def _is_eeprom(directory: Path) -> bool:
    if (directory / flashcopy.MANIFEST).is_file():
        try:
            flashcopy.manifest(directory)
            return False
        except flashcopy.BackupFailed:
            pass
    return (directory / EEPROM_MANIFEST).is_file()


def verify(args) -> int:
    if _is_eeprom(args.directory):
        if args.compare_chip:
            raise flashcopy.BackupFailed("--compare-chip is for flash backups: the settings memory cannot be read "
                                         "without changing settings")
        from .eeprom import stored

        found = stored.problems(args.directory)
    else:
        found = flashcopy.problems(args.directory)
    if found:
        say("NOT a usable backup: " + "; ".join(found))
        return 1
    say("The backup is complete, unchanged, and its checks pass.")
    if not args.compare_chip:
        return 0
    if not args.unit:
        raise flashcopy.BackupFailed("--compare-chip needs --unit, to see whether a write is unfinished")
    folder = private.of(args.unit, args.folder)
    image, doc = flashcopy.load(args.directory)
    if doc["label"] != folder.label:
        raise flashcopy.BackupFailed(f"the backup is of the monitor {doc['label']!r}, not {folder.label!r}")
    health.check(folder)
    say("Comparing with the monitor, about 10 minutes. It restarts at the end.")
    with readonly.connected(args.simulate) as reading:
        sectors = flashcopy.compare(image, reading.read, CHUNK, say)
    if not sectors:
        say("The chip holds exactly this backup.")
        return 0
    say(f"The chip differs from this backup in {len(sectors)} sectors, from {sectors[0]:#x} to {sectors[-1]:#x}. That is "
        "normal after a later write. `fwtool status` shows what is installed now.")
    return 3


def info(args) -> int:
    if _is_eeprom(args.directory):
        from .eeprom import stored

        lines = stored.info(args.directory)
    else:
        lines = flashcopy.info(args.directory)
    say("\n".join([*lines, "", flashcopy.KEEP_PRIVATE]))
    return 0


def copy_records(args) -> int:
    for path in private.copy_records(args.source, private.of(args.unit, args.folder)):
        say(f"Copied to {path}. The old folder is unchanged and is not used from now on.")
    return 0


def run(argv: list[str]) -> int:
    if argv[:1] == ["eeprom"]:
        from .eeprom import cli

        return cli.backup(argv[1:])
    args = parser().parse_args(argv)
    try:
        return {"flash": backup_flash, "verify": verify, "info": info, "copy-records": copy_records}[args.verb](args)
    except REFUSALS as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. No backup was completed.", file=sys.stderr)
        return 130
    except (OSError, TimeoutError) as e:
        print(f"Failed: {e}. Nothing was written to the monitor.", file=sys.stderr)
        return 2
