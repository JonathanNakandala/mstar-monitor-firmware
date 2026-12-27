"""`fwtool verify-signature FILE --updater PROGRAM`: does a Dell update file carry a valid signature? Reads files only.

Dell's update program checks an ECDSA signature in the last 0x260 bytes of its .dat file. Images made here are raw flash
images without one, and writing over the flash bus never looks at it. Nothing here can make a signature.

PROGRAM is Dell's own MonitorFirmwareUpdateUtility, for Mac or Windows, from Dell's download for the monitor: it holds
the public key.
"""

import argparse
from pathlib import Path

from . import helptext
from .signature import updater_key

NOTE = "Dell's update program would refuse this file. `fwtool flash` does not look at the signature."


def report(path: Path, updater: Path) -> tuple[int, list[str]]:
    info = updater_key.check_file(path.read_bytes(), updater_key.key_of(updater.read_bytes()))
    says = f"{info['model']} {info['version']} built {info['built']} tag {info['tag']}"
    match info["status"]:
        case "valid":
            return 0, [f"signature valid: {says}"]
        case "invalid":
            return 1, [f"signature INVALID: the trailer says {says}, but the content does not match its signature "
                       "(changed or damaged)", NOTE]
    return 2, ["no signature: the file has no Dell trailer (a raw flash image, as `fwtool build` makes)", NOTE]


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="fwtool verify-signature", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=helptext.command_epilog("verify-signature"))
    ap.add_argument("file", type=Path, help="a Dell .dat file or a raw flash image")
    ap.add_argument("--updater", type=Path, required=True, metavar="PROGRAM", help="Dell's update program, for its public key")
    return ap


def run(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    try:
        code, lines = report(args.file, args.updater)
    except (OSError, ValueError) as e:
        print(f"Cannot check: {e}")
        return 2
    print("\n".join(lines))
    return code
