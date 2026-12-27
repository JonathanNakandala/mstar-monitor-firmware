"""`fwtool restore flash|eeprom`: put a backup back.

  fwtool restore flash --from BACKUP --current BACKUP --unit LABEL
        dry run: checks both backups and shows what would be written
  fwtool restore flash ... --preflight-report FILE --session NAME --write [--boot-critical] [--no-programmer]
        writes it, through `fwtool flash` with every check and record that any write needs

--from is the backup that goes back, --current a backup of the chip as it is now (`fwtool backup flash`). Both are folders
made by `fwtool backup`, complete and unchanged, and of this monitor. To undo one write, `fwtool restore --session NAME`
is the way. To get Dell's menu back, `fwtool stock menu-off` is enough and safer. Only ever done on a simulated chip.

  fwtool restore eeprom --help        the settings memory. NEVER TRIED on a monitor
"""

import argparse
import sys
from pathlib import Path

from . import builder, flashcopy, gate, ladder, private


class NotRestored(Exception):
    """Refused before anything was opened."""


def pair(wanted: Path, now: Path, label: str) -> tuple[int, ...]:
    """The sectors that differ between the two backups, after checking that both are of the monitor `label`."""
    images = []
    for option, folder in (("--from", wanted), ("--current", now)):
        image, doc = flashcopy.load(folder)
        if doc["label"] != label:
            raise NotRestored(f"{option} is a backup of the monitor {doc['label']!r}, not {label!r}")
        images.append(image)
    sectors = builder.changed_sectors(images[1], images[0])
    if not sectors:
        raise NotRestored("the two backups are equal: there is nothing to put back")
    ours = ladder.all_sectors() | {gate.SCRATCH_SECTOR, gate.PAGE_SCRATCH_SECTOR}
    if strange := [s for s in sectors if s not in ours]:
        raise NotRestored(f"the backups also differ in {len(strange)} sectors that this tool never writes, first "
                          f"{strange[0]:#x}: they are of two monitors, or the chip was changed by something else")
    return sectors


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool restore flash", description=__doc__, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--from", dest="wanted", type=Path, required=True, help="the backup folder that goes back")
    p.add_argument("--current", type=Path, required=True, help="a backup folder of the chip as it is now")
    p.add_argument("--unit", required=True, help="your label for the monitor")
    p.add_argument("--folder", type=Path, help=f"where the private folders are (default {private.DEFAULT}, or ${private.ENV})")
    p.add_argument("--preflight-report", type=Path, help="as for `fwtool flash`")
    p.add_argument("--session", help="a new name for this write")
    p.add_argument("--write", action="store_true", help="really write. Without it nothing is opened")
    p.add_argument("--boot-critical", action="store_true", help="allow sectors that the start-up check covers")
    p.add_argument("--no-programmer", action="store_true",
                   help="without the record programmer-proven: only back to the chip as it was first read. A failed write "
                        "can leave the monitor permanently dead")
    p.add_argument("--simulate", type=Path, help="write to a simulated chip that holds this file")
    return p


def flash(argv: list[str]) -> int:
    from . import cli

    args = parser().parse_args(argv)
    try:
        label = private.check_label(args.unit)
        if args.write and not args.session:
            raise NotRestored("--write needs --session, a new name for this write")
        if args.write and not (args.preflight_report or args.simulate):
            raise NotRestored("--write needs --preflight-report, as `fwtool flash` does")
        sectors = pair(args.wanted, args.current, label)
    except (NotRestored, flashcopy.BackupFailed, private.PlaceRefused, OSError) as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 1
    print(f"Both backups are complete and of {label!r}. {len(sectors)} sectors would be written.", flush=True)
    options = ["flash", "--base", str(args.current / flashcopy.READS[0]), "--target",
               str(args.wanted / flashcopy.READS[0]), "--unit", label]
    for name in ("folder", "preflight_report", "session", "simulate"):
        if (value := getattr(args, name)) is not None:
            options += [f"--{name.replace('_', '-')}", str(value)]
    options += [f"--{name.replace('_', '-')}" for name in ("write", "boot_critical", "no_programmer") if getattr(args, name)]
    return cli.main(options)


def run(argv: list[str]) -> int:
    if argv[0] == "eeprom":
        from .eeprom import cli

        return cli.put_back(argv[1:])
    return flash(argv[1:])
