"""`fwtool hdmi backup`: read the whole flash twice over HDMI, from a Linux computer, into the private folder.

    sudo python3 fwtool hdmi backup --unit LABEL --folder DIR    # about two and a half hours
    python3 fwtool hdmi compare ONE.bin TWO.bin                  # anywhere, opens no device

Read-only: no erase or program command is ever built. The files hold the monitor's keys: keep them private. Nothing here
prints a byte of them. The monitor is reset at the end, also after an error or Ctrl-C, unless its flash would not start it.
With sudo give --folder, because the default folder would be root's; the files are made for the user who called sudo.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import recover_reuse  # noqa: F401  (the structlog stand-in; must come first)
from .. import flashcopy, health, private, readonly
from . import linux_i2c as ddc

SIZE = 16 * 1024 * 1024
RETRIES = 3


def spans(size: int, chunk: int):
    """(address, length) pieces covering all `size` bytes, none longer than `chunk`."""
    for at in range(0, size, chunk):
        yield at, min(chunk, size - at)


def read_at(bus, address: int, length: int) -> bytes:
    command = bytes([ddc.WRITE, 0x03]) + address.to_bytes(3, "big")
    bus.transfer(ddc.ISP_CHIP, command)
    data = bus.transfer(ddc.ISP_CHIP, bytes([ddc.READ]), length)
    bus.transfer(ddc.ISP_CHIP, bytes([ddc.END]))
    return data


def read_checked(bus, address: int, length: int, log) -> bytes:
    for attempt in range(1, RETRIES + 1):
        try:
            return read_at(bus, address, length)
        except OSError as error:
            log(f"retry {attempt}/{RETRIES} at {address:#08x}: {error.strerror or error}")
            try:
                bus.transfer(ddc.ISP_CHIP, bytes([ddc.END]))
            except OSError:
                pass
    raise OSError(f"gave up reading at {address:#08x}")


def differences(a_path: Path, b_path: Path) -> list[int]:
    """Offsets where the two images differ."""
    if a_path.stat().st_size != SIZE or b_path.stat().st_size != SIZE:
        raise ValueError("both files must be 16 MiB")
    found = []
    with open(a_path, "rb") as a, open(b_path, "rb") as b:
        for address, length in spans(SIZE, 65536):
            x, y = a.read(length), b.read(length)
            if x != y:
                found.extend(address + i for i in range(length) if x[i] != y[i])
    return found


def report(found: list[int]) -> str:
    if not found:
        return "Identical, all 16 MiB."
    sectors = sorted({offset & ~0xFFF for offset in found})
    listed = ", ".join(f"{s:#08x}" for s in sectors[:12]) + (" ..." if len(sectors) > 12 else "")
    return f"DIFFERENT: {len(found)} bytes in {len(sectors)} sectors: {listed}"


def run_backup(args, find=None, sleep=time.sleep) -> int:
    folder = private.of(args.unit, args.folder)
    health.check(folder)
    folder.create("flash")  # refuse a bad place now, not after the monitor went dark
    where, bus = (find or (lambda: ddc.find_bus(ddc.ddc_buses())))()
    print(f"Dell UP2718Q found on {where}. Reading the whole flash twice, about two and a half hours. The picture goes; the "
          "monitor restarts at the end. Do not take its power away.", flush=True)
    hold = None

    def look(image: bytes) -> None:
        nonlocal hold
        hold = flashcopy.start_problem(image)

    with readonly.signals_as_interrupt():
        try:
            identity = ddc.read_id(bus, sleep=sleep)
            if identity != ddc.EXPECTED_ID:
                raise OSError(f"unexpected flash id {identity.hex(' ')}")
            out = flashcopy.take(folder, lambda at, n: read_checked(bus, at, n, print), route="hdmi", chunk=args.chunk,
                                 chip_id=identity.hex(), on_read=look)
        finally:
            with readonly.undisturbed():
                _leave(bus, hold, sleep)
    print(f"Backup complete: {out}\n{flashcopy.KEEP_PRIVATE}")
    return 0


def _leave(bus, hold: str | None, sleep) -> None:
    if hold:
        print(f"The monitor was NOT restarted: its flash would not start it again ({hold}). Leave the power and the cables "
              "as they are, and read docs/recovery.md.", file=sys.stderr)
        return
    for attempt in range(3):
        try:
            ddc.leave_isp(bus, sleep=sleep)
            print("Reset sent: the monitor restarts.")
            return
        except OSError:
            sleep(1.0)
    print("The reset was not acknowledged. Run `fwtool hdmi reset --no-write-is-unfinished`.", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fwtool hdmi", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    verbs = parser.add_subparsers(dest="verb", required=True)
    read = verbs.add_parser("backup")
    read.add_argument("--unit", required=True, help="your own label for the monitor, not its serial number")
    read.add_argument("--folder", type=Path, help=f"where the private folders are (default {private.DEFAULT}, or "
                                                  f"${private.ENV})")
    read.add_argument("--chunk", type=int, default=4096, choices=[1024, 2048, 4096, 8192],
                      help="bytes per read; lower if reads fail")
    compare = verbs.add_parser("compare")
    compare.add_argument("first", type=Path)
    compare.add_argument("second", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.verb == "compare":
            found = differences(args.first, args.second)
            print(report(found))
            return 1 if found else 0
        return run_backup(args)
    except KeyboardInterrupt:
        print("Interrupted. No backup was completed.", file=sys.stderr)
        return 130
    except (OSError, ValueError, flashcopy.BackupFailed, health.Unfinished, private.PlaceRefused) as error:
        print(f"Failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
