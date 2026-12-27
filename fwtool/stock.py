"""`fwtool stock ...`: the ways back to Dell's own firmware. Files only: nothing here opens the monitor.

  fwtool stock menu-off --base CURRENT --out FILE       switch the custom menu off. The normal way back
  fwtool stock whole-chip --base CURRENT --first FIRST  the whole chip as it was before the first write

CURRENT is a whole read of the chip as it is now (`fwtool backup flash`), FIRST the backup you made before anything was
written. Both commands print the `fwtool flash` command that does the write, with all of its checks.

menu-off fills one sector (0x374000), the menu manager's, with zeros. The loader then finds no module and Dell's menu
runs. It is the smallest safe write that does this:
  - the start-up check does not cover that sector, so a write cut off anywhere in it cannot stop the monitor starting;
  - an empty manager sector under the loader is the state the monitor ran in between two installation steps;
  - the menu copies, the loader and the start-up clamp stay. `fwtool restore --session NAME` switches the menu on again.
What remains is not byte for byte Dell's firmware.

whole-chip makes every byte what it was. It rewrites sectors that the start-up check covers: a failed write can leave the
monitor dead. It has only been done on a simulated chip. Use menu-off unless you must have the exact original, and do
menu-off first in any case.
"""

import argparse
import sys
from pathlib import Path

from . import builder, flashcopy, inputs, installed, ladder, layout, module, private

EMPTY = bytes(layout.SECTOR)  # as in the stock image, not erased flash: this is the state seen on the monitor


class NoWay(Exception):
    """The image asked for cannot be made. Nothing was written."""


def menu_off(current: bytes) -> bytes:
    """`current` with the manager's sector as the stock image has it."""
    found = installed.describe(current)
    if not found.known:
        raise NoWay("this is not a UP2718Q flash image that the tool knows")
    if not found.starts:
        raise NoWay("a monitor with this content would not start; switching the menu off does not mend that. Read "
                    "docs/recovery.md")
    at = layout.MODULE_AREA
    if current[at : at + 4] != module.MAGIC:
        raise NoWay("the menu is off already: no module is there for the loader to start")
    if not found.manager:
        raise NoWay("the module in the manager's sector is not one this tool knows, so it cannot say what taking it "
                    "away does. `fwtool restore` with the session that wrote it takes it back")
    if not found.loader:
        raise NoWay("the manager is there but this tool's loader is not: nothing starts the menu")
    image = current[:at] + EMPTY + current[at + layout.SECTOR :]
    after = installed.describe(image)
    if not after.starts or after.runs is not None or list(builder.changed_sectors(current, image)) != [at]:
        raise NoWay("the image did not come out as expected; nothing was made")
    return image


def whole_chip(current: bytes, first: bytes) -> tuple[int, ...]:
    """The sectors that turn `current` into the first backup. Refuses anything but the way back to a stock chip."""
    found = installed.describe(first)
    if not found.known or not found.starts:
        raise NoWay("the first backup is not an image of a UP2718Q that would start")
    if not found.stock:
        raise NoWay("the first backup is not stock: something of this project was installed when it was made")
    if not installed.describe(current).known:
        raise NoWay("--base is not a UP2718Q flash image that the tool knows")
    sectors = builder.changed_sectors(current, first)
    if not sectors:
        raise NoWay("the chip holds the first backup already")
    if strange := sorted(set(sectors) - ladder.all_sectors()):
        raise NoWay(f"the chip also differs in {len(strange)} sectors that this tool never installs in, first "
                    f"{strange[0]:#x}. These two images may be of two monitors")
    return sectors


def _span(sectors) -> str:
    return f"{len(sectors)} sector{'s' if len(sectors) != 1 else ''} ({', '.join(map(hex, sectors[:6]))}" + (
        ", ...)" if len(sectors) > 6 else ")")


def _next(base: Path, target: Path, name: str, extra: str = "") -> str:
    common = f"  fwtool flash --base '{base}' --target '{target}'{extra}"
    return ("Next, make the report and look at the plan (neither opens the monitor):\n"
            f"  mstarfw preflight '{target}' --reference '{base}' --target usb --family dell-up2718q --format json > report.json\n"
            f"{common} --preflight-report report.json\n"
            "then write it:\n"
            f"{common} --preflight-report report.json --session {name} --unit LABEL --write")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fwtool stock", description=__doc__, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    verbs = p.add_subparsers(dest="verb", required=True, metavar="menu-off|whole-chip")
    off = verbs.add_parser("menu-off", help="make the image that switches the custom menu off")
    off.add_argument("--base", type=Path, required=True, help="a whole read of the chip as it is now")
    off.add_argument("--out", type=Path, required=True, help="the image to make, outside any repository")
    whole = verbs.add_parser("whole-chip", help="check the way back to the first backup")
    whole.add_argument("--base", type=Path, required=True, help="a whole read of the chip as it is now")
    whole.add_argument("--first", type=Path, required=True, help="the backup folder, or read-1.bin, from before the first write")
    return p


def _first(path: Path) -> tuple[Path, bytes]:
    if path.is_dir():
        image, _ = flashcopy.load(path)
        return path / flashcopy.READS[0], image
    return path, inputs.read(path)


def run(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    try:
        current = inputs.read(args.base)
        if args.verb == "menu-off":
            if reason := private.place_problem(args.out):
                raise NoWay(f"the image holds this monitor's keys and serial number: {reason}")
            image = menu_off(current)
            private.write_new(args.out, image)
            print(f"Made {args.out}. It differs in {_span([layout.MODULE_AREA])}, outside the start-up check.\n"
                  f"{_next(args.base, args.out, 'menu-off')}\nThe same session switches the menu on again: fwtool "
                  "restore --session menu-off --unit LABEL --write")
            return 0
        path, first = _first(args.first)
        sectors = whole_chip(current, first)
        critical = builder.boot_critical(current, sectors)
        print(f"Going back to the first backup rewrites {_span(sectors)}; the start-up check covers {len(critical)} of "
              "them.\nIf the write fails there, the monitor may never start again. This was only ever done on a "
              "simulated chip.\nTo have Dell's menu back, `fwtool stock menu-off` is enough, and safer.\n"
              "The write is accepted only if this backup is the read in the records (two-reads) of the monitor.\n"
              "If it is cut off, `fwtool resume --session whole-chip --no-programmer` finishes it. It cannot be undone halfway.\n"
              f"{_next(args.base, path, 'whole-chip', ' --boot-critical --no-programmer')}")
        return 0
    except (NoWay, inputs.NotForFlash, flashcopy.BackupFailed, OSError) as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 1
