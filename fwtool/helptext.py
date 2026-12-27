"""What each fwtool command does, what it touches, what it needs and which options apply.

The one place for this text: `--help` prints it, and scripts/gen_cli_reference.py writes
docs/reference/fwtool.md from it. Keep it in step with cli._run, record.py and sigverify.py
(tests/test_cli_reference.py checks the names).
"""

import argparse
from typing import NamedTuple


class Command(NamedTuple):
    help: str
    access: str  # reads files / writes files / talks to the monitor / writes the monitor's flash
    needs: str
    options: tuple[str, ...]  # option names without "--"
    example: str


_DEVICE = ("i2c-khz", "halt-khz", "usb-read-wait", "no-reset", "no-halt", "simulate")
_WRITE = ("session", "unit", "folder", "no-programmer", "eeprom-backup", "fwtool-report", "locked-span", "fast-pages",
          "no-link-test", *_DEVICE)
_LEDGER = "the records for --unit (see `fwtool record --help`)"

COMMANDS: dict[str, Command] = {
    "identify": Command(
        "ask the connected monitor which one it is",
        "talks to the monitor: read-only questions, the picture stays",
        "the USB cable",
        (), "fwtool identify"),
    "status": Command(
        "show what is installed on the monitor or in an image, and whether it fits together",
        "with --image reads files only; without it talks to the monitor and only reads. It restarts at the end",
        "--image, or --unit",
        (), "fwtool status --image image.bin"),
    "backup flash": Command(
        "read the whole flash chip twice into your private folder",
        "talks to the monitor and only reads; writes new files into the private folder. The monitor restarts at the end",
        "--unit",
        (), "fwtool backup flash --unit my-monitor"),
    "backup eeprom": Command(
        "read the settings memory, guided",
        "talks to the monitor. It writes no memory itself, but switches FACTORY MODE on and off, which changes three settings "
        "that you put back by hand",
        "--unit, and a sentence typed at the prompt",
        (), "fwtool backup eeprom --unit my-monitor"),
    "backup verify": Command(
        "check that a backup is complete and unchanged",
        "reads files only; with --compare-chip talks to the monitor and only reads. It restarts at the end",
        "the backup folder; with --compare-chip also --unit",
        (), "fwtool backup verify backup-folder"),
    "backup info": Command(
        "say what a backup is of, without anything that belongs to one monitor",
        "reads files only",
        "the backup folder",
        (), "fwtool backup info backup-folder"),
    "backup copy-records": Command(
        "copy an existing record folder into the private folder. The old one stays",
        "reads files; writes new files into the private folder",
        "the old folder and --unit",
        (), "fwtool backup copy-records old-records --unit my-monitor"),
    "stock menu-off": Command(
        "make the image that switches the custom menu off. The normal way back to Dell's menu",
        "reads files; writes --out (a new file; an existing one is refused). `flash` writes that image to a monitor",
        "--base, --out",
        (), "fwtool stock menu-off --base now.bin --out menu-off.bin"),
    "stock whole-chip": Command(
        "check the way back to the first backup, byte for byte, and show how to write it",
        "reads files only",
        "--base, --first",
        (), "fwtool stock whole-chip --base now.bin --first first-backup"),
    "restore flash": Command(
        "put a flash backup back, through the same checks as `flash`. Only done on a simulated chip so far",
        "without --write reads files only; with --write writes the monitor's flash",
        "--from, --current, --unit. To write: what `flash` needs",
        (), "fwtool restore flash --from old-backup --current backup-of-now --unit my-monitor"),
    "restore eeprom": Command(
        "write areas of the settings memory back. NEVER TRIED on a monitor: it can lose the factory calibration for good",
        "without --write reads files only; with --write switches factory mode on and writes the monitor's settings memory",
        "--from, --unit. To write: --write, --i-accept-untested-eeprom-restore and sentences typed at the prompt",
        (), "fwtool restore eeprom --from backup-folder --unit my-monitor"),
    "wake": Command(
        "restart a healthy monitor that stays dark in programming mode",
        "talks to the monitor, only reads, and sends a restart. Refused while a write may be unfinished",
        "--unit",
        (), "fwtool wake --unit my-monitor"),
    "hdmi": Command(
        "programming mode over the HDMI cable, from a Linux computer: check, id, wait, reset, backup, compare, recover, bundle",
        "with check, compare and bundle talks to no flash chip; the others talk to the monitor, and only recover with --write "
        "writes the monitor's flash",
        "Linux, root and the HDMI cable. `fwtool hdmi` lists the commands, `fwtool hdmi recover --help` one of them",
        (), "fwtool hdmi"),
    "build": Command(
        "apply patch manifests to a base dump and build one image",
        "reads files; writes NAME.bin and NAME.json into --out (refused if either exists)",
        "--base, --patch, --out",
        ("base", "patch", "out"),
        "fwtool build --base dump.bin --patch patch.json --out out"),
    "scratch": Command(
        "make a test image: the base plus one test sector",
        "reads files; writes --out (a new file; an existing one is refused)",
        "--base, --out",
        ("base", "out", "programmer", "page"),
        "fwtool scratch --base dump.bin --out scratch.bin"),
    "copy": Command(
        "put one of the menu manager's two code copies into an image",
        "reads files; writes --out (a new file; an existing one is refused). `flash` writes that image to a monitor",
        "--base, --body, --info, --copy, --sequence, --out",
        ("base", "out", "body", "info", "copy", "sequence"),
        "fwtool copy --base dump.bin --body menu.bin --info menu.json --copy a --sequence 1 --out copy.bin"),
    "calibration": Command(
        "put the HDR calibration into one of its two copies in an image, or erase a copy",
        "reads files; writes --out (a new file; an existing one is refused). `flash` writes that image to a monitor. "
        "The per-unit number is taken from the EEPROM backup and not printed",
        "--base, --copy, --out; to fill a copy also --block, --sequence and --eeprom-backup; or --erase",
        ("base", "out", "copy", "block", "table", "sequence", "eeprom-backup", "start", "erase"),
        "fwtool calibration --base image.bin --block all.hdr2 --table reference=reference.table --copy a --sequence 1 "
        "--eeprom-backup backup --out cal.bin"),
    "module": Command(
        "put a module into free flash in an image",
        "reads files; writes --out (a new file; an existing one is refused)",
        "--base, --module, --out",
        ("base", "module", "out", "module-area"),
        "fwtool module --base dump.bin --module module.bin --out image.bin"),
    "disarm": Command(
        "make an image with the module's header erased",
        "reads files; writes --out (a new file; an existing one is refused)",
        "--base, --out",
        ("base", "out", "module-area"),
        "fwtool disarm --base dump.bin --out image.bin"),
    "round-trip": Command(
        "repack the base with no patch, as a check of the builder",
        "reads files only",
        "--base",
        ("base",),
        "fwtool round-trip --base dump.bin"),
    "slot-b": Command(
        "make the files for a second boot slot, or for an update of an armed one",
        "reads files; writes new files into --out (refused if one of them exists). The programmer-only "
        "files are for an external programmer",
        "--current, --image, --out",
        ("current", "image", "out", "keep-header"),
        "fwtool slot-b --current dump.bin --image image.bin --out slot"),
    "flash": Command(
        "write an image to the monitor; without --write only show the plan",
        "without --write reads files only; with --write writes the monitor's flash and a session "
        "directory with a backup of the whole chip",
        "--base and --target. To write: --write, --session, --unit, --preflight-report and " + _LEDGER +
        "; --boot-critical for sectors the boot loader checks; with --no-programmer a sentence typed at "
        "the prompt",
        ("base", "target", "write", "preflight-report", "build-report", "verify-report", "boot-critical",
         "slot-b", *_WRITE),
        "fwtool flash --base dump.bin --target image.bin"),
    "resume": Command(
        "finish an interrupted write from its session directory",
        "without --write prints only; with --write writes the monitor's flash",
        "--session. To write: --write, --unit and " + _LEDGER,
        ("write", "slot-b", *_WRITE),
        "fwtool resume --session clamp"),
    "restore": Command(
        "put the chip back to the backup in a session directory",
        "without --write prints only; with --write writes the monitor's flash",
        "--session. To write: --write, --unit and " + _LEDGER,
        ("write", *_WRITE),
        "fwtool restore --session clamp"),
    "quick-disarm": Command(
        "change one byte of the module magic so that the boot loader does not take the module",
        "with neither --probe nor --write opens nothing; --probe talks to the monitor and only reads "
        "(it enters ISP mode and sends no reset); --write writes the monitor's flash (one byte), "
        "with no session or backup",
        "to write: --write, --unit and the records two-reads, rehearsal and test-sector",
        ("probe", "write", "wait", "unit", "folder", *_DEVICE),
        "fwtool quick-disarm --probe"),
    "identity-rewrite": Command(
        "erase the trailer sector 0x2c2000 and program the same bytes back (step trailer-rewrite)",
        "without --execute reads files only; with --execute writes the monitor's flash and a session "
        "directory with a backup of the whole chip",
        "--base. To write: --execute (not --write), --session, --unit, --preflight-report and " + _LEDGER,
        ("base", "execute", "session", "unit", "folder", "preflight-report", "build-report", "verify-report",
         "no-link-test", "fast-pages", *_DEVICE),
        "fwtool identity-rewrite --base dump.bin"),
    "record": Command(
        "check the evidence of a step and add it to the monitor's records",
        "reads files only; with --append writes the record file. Opens no device",
        "the step, --unit, --outcome and the evidence (--session, --dump or --log)",
        (),  # its own parser: record.py
        "fwtool record rehearsal --unit my-monitor --session clamp --outcome pass"),
    "verify-signature": Command(
        "report whether a file carries a valid Dell updater signature",
        "reads files only",
        "the file, and --updater: Dell's own update program, which holds the key",
        (),  # its own parser: sigverify.py
        "fwtool verify-signature update.dat --updater updater.exe"),
}

# Commands with their own parser, dispatched in cli.main before the main parser.
SEPARATE = ("identify", "status", "wake", "backup flash", "backup eeprom", "backup verify", "backup info",
            "backup copy-records", "stock menu-off", "stock whole-chip", "restore flash", "restore eeprom", "hdmi", "record",
            "verify-signature")


def parsers() -> dict[str, argparse.ArgumentParser]:
    """The parser of each command that has its own, except `hdmi`, whose commands have one each."""
    from . import backup, look, putback, record, sigverify, stock
    from .eeprom import cli as eeprom

    out = {name: look.parser() for name in ("identify", "status", "wake")}
    for word, parser in (("backup", backup.parser()), ("stock", stock.parser())):
        verbs = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        out |= {f"{word} {verb}": sub for verb, sub in verbs.choices.items()}
    return out | {"backup eeprom": eeprom.backup_parser(), "restore flash": putback.parser(),
                  "restore eeprom": eeprom.restore_parser(), "record": record.parser(),
                  "verify-signature": sigverify.parser()}


def epilog() -> str:
    """The end of `fwtool --help`."""
    lines = ["commands, and what each one touches:"]
    for name, c in COMMANDS.items():
        lines += [f"  {name}: {c.help}", f"      {c.access}."]
    lines += ["", "examples (none of these writes to a monitor):"]
    lines += [f"  {c.example}" for c in COMMANDS.values()]
    return "\n".join(lines)


def command_epilog(name: str) -> str:
    """The end of the --help of a command with its own parser."""
    c = COMMANDS[name]
    return f"Access: {c.access}.\n\nexample:\n  {c.example}"
