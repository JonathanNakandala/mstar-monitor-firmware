"""The flash over the HDMI cable's DDC lines, from a Linux computer (programming mode at I2C address 0x49). Needs root.

Nothing is erased or programmed. After a good read the monitor is reset, to leave programming mode: unplugging the mains
alone did not leave it once. Standard library only. `python3 fwtool hdmi check|id|wait|reset` come here.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import threading
import time
from pathlib import Path

from .. import power

I2C_RDWR, I2C_M_RD = 0x0707, 0x0001
EDID_CHIP, ISP_CHIP = 0x50, 0x49
END, READ, WRITE, RDID, RESET = 0x12, 0x11, 0x10, 0x9F, 0x24
EXPECTED_ID = bytes.fromhex("c22018")


class Msg(ctypes.Structure):
    _fields_ = [
        ("addr", ctypes.c_uint16),
        ("flags", ctypes.c_uint16),
        ("len", ctypes.c_uint16),
        ("buf", ctypes.POINTER(ctypes.c_uint8)),
    ]


class Rdwr(ctypes.Structure):
    _fields_ = [("msgs", ctypes.POINTER(Msg)), ("nmsgs", ctypes.c_uint32)]


class I2cDev:
    def __init__(self, path: str) -> None:
        import fcntl

        self.ioctl = fcntl.ioctl
        self.fd = os.open(path, os.O_RDWR)

    def transfer(self, chip: int, data: bytes, read: int = 0) -> bytes:
        """One transaction: write `data`, then (repeated START) read `read` bytes."""
        out = (ctypes.c_uint8 * len(data))(*data)
        back = (ctypes.c_uint8 * read)()
        msgs = [Msg(chip, 0, len(data), out)]
        if read:
            msgs.append(Msg(chip, I2C_M_RD, read, back))
        array = (Msg * len(msgs))(*msgs)
        self.ioctl(self.fd, I2C_RDWR, Rdwr(array, len(msgs)))
        return bytes(back)

    def close(self) -> None:
        os.close(self.fd)


class Plan:
    """Prints the traffic and answers like the expected flash."""

    def transfer(self, chip: int, data: bytes, read: int = 0) -> bytes:
        print(f"  {chip:#04x}: write {data.hex(' ')}" + (f", read {read}" if read else ""))
        return EXPECTED_ID[:read]


def is_target(edid: bytes) -> bool:
    return edid[8:10] == b"\x10\xac" and b"UP2718Q" in edid


def ddc_buses(root: Path = Path("/sys/class/i2c-dev")) -> list[str]:
    """The graphics card's DDC buses. SMBus and other adapters are never touched."""
    found = []
    for entry in sorted(root.glob("i2c-*"), key=lambda p: int(p.name.split("-")[1])):
        name = (entry / "name").read_text()
        if name.startswith(("nvkm-", "i915", "AMDGPU DM")) and "-aux-" not in name:
            found.append(f"/dev/{entry.name}")
    return found


def find_bus(paths: list[str], open_bus=I2cDev):
    matches = []
    for path in paths:
        try:
            bus = open_bus(path)
        except PermissionError:
            continue  # access was granted for the monitor's bus only
        try:
            edid = bus.transfer(EDID_CHIP, b"\x00", 128)
        except OSError:
            edid = b""
        if is_target(edid):
            matches.append((path, bus))
        else:
            bus.close()
    if len(matches) != 1:
        raise OSError(
            f"wanted one bus with a Dell UP2718Q, found {len(matches)}: "
            f"{[p for p, _ in matches]} of {paths}"
        )
    return matches[0]


def read_id(bus, sleep=time.sleep) -> bytes:
    def send(data: bytes, read: int = 0) -> bytes:
        answer = bus.transfer(ISP_CHIP, data, read)
        sleep(0.01)
        return answer

    try:
        send(b"MSTAR")
    except OSError as first:
        # Either no ISP slave here, or it is already in ISP mode and END gets through.
        try:
            send(bytes([END]))
        except OSError:
            raise first from None
    send(bytes([END]))
    send(bytes([WRITE, RDID]))
    identity = send(bytes([READ]), 3)
    send(bytes([END]))
    return identity


def leave_isp(bus, sleep=time.sleep) -> None:
    """End any open transaction, then reset the scaler. Only when no write was interrupted."""
    for byte in (END, RESET):
        bus.transfer(ISP_CHIP, bytes([byte]))
        sleep(0.01)


class Stamp:
    """Prints lines with the seconds since the last mark."""

    def __init__(self, clock=time.monotonic) -> None:
        self.clock, self.since = clock, clock()

    def __call__(self, text: str, mark: bool = False) -> None:
        now = self.clock()
        if mark:
            self.since = now
        print(f"+{now - self.since:8.2f}s  {text}", flush=True)


def watch_keys(log: Stamp) -> None:
    for note in sys.stdin:
        log(f"MARK {note.strip()}", mark=True)


def wait_for_id(bus, log, clock=time.monotonic, sleep=time.sleep, timeout=180.0, hold=30.0) -> bool:
    """Ask until the flash answers, hold `hold` seconds, ask again, then reset.

    Returns whether the expected id was ever read. A reset is tried on every way out, Ctrl-C
    included, because removing mains did not leave ISP mode on this monitor.
    """
    start, last, found = clock(), None, False
    try:
        while clock() - start < timeout:
            try:
                answer = read_id(bus, sleep=sleep).hex(" ")
            except OSError as error:
                answer = f"no answer ({error.strerror or error})"
            if answer != last:
                log(answer)
                last = answer
            if answer == EXPECTED_ID.hex(" "):
                found = True
                log(f"answered. Holding {hold:.0f} s: watch whether the logo or a picture appears")
                sleep(hold)
                try:
                    log(f"again after the hold: {read_id(bus, sleep=sleep).hex(' ')}")
                except OSError as error:
                    log(f"no answer after the hold ({error.strerror or error})")
                break
            sleep(0.1)
    finally:
        try:
            leave_isp(bus, sleep=sleep)
            log("reset sent and acknowledged")
        except OSError:
            log("reset not acknowledged: if the monitor stays dark, run `fwtool hdmi reset`")
    return found


def unfinished() -> list[str]:
    """What the private folders on this computer say about any monitor. The records may be on another computer."""
    from .. import health, private

    try:
        base = private.base()
    except private.PlaceRefused:
        return []
    if not base.is_dir():
        return []
    return [text for root in sorted(base.iterdir()) if root.is_dir() for text in health.problems(private.Folder(root))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fwtool hdmi", description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="EDID only, no ISP")
    group.add_argument("--execute", action="store_true", help="EDID, then the JEDEC id")
    group.add_argument("--reset", action="store_true", help="leave ISP mode: resets the monitor")
    parser.add_argument("--stay", action="store_true", help="with id: send no reset")
    parser.add_argument("--no-write-is-unfinished", action="store_true",
                        help="needed by reset: you say that no write to this monitor was interrupted. A reset starts what is "
                             "in the flash, and half written flash may not start")
    group.add_argument(
        "--wait", action="store_true", help="start with mains out: ask until it answers, then reset"
    )
    args = parser.parse_args(argv)
    if not (args.check or args.execute or args.reset or args.wait):
        print("Dry run, nothing is opened. Traffic for the id:")
        read_id(Plan(), sleep=lambda _: None)
        return 0
    if args.reset and not args.no_write_is_unfinished:
        parser.error("reset needs --no-write-is-unfinished: after an interrupted write a reset can be the end of the monitor")
    if not args.check and (found := unfinished()):
        print("Stopped: a write may be unfinished: " + "; ".join(found) + ". Do not reset the monitor and do not take its "
              "power away; finish that write first.", file=sys.stderr)
        return 1
    try:
        path, bus = find_bus(ddc_buses())
        print(f"Monitor found on {path}.")
        if args.check:
            return 0
        if args.reset:
            leave_isp(bus)
            print("Reset sent and acknowledged.")
            return 0
        if args.wait:
            log = Stamp()
            threading.Thread(target=watch_keys, args=(log,), daemon=True).start()
            log("asking now. Press Return as you plug in mains, and again when the logo appears")
            return 0 if wait_for_id(bus, log) else 1
        identity = read_id(bus)
    except OSError as error:
        print(f"Failed: {error}", file=sys.stderr)
        print(f"If the monitor stays dark: {power.STAYS_DARK}", file=sys.stderr)
        return 1
    print(f"JEDEC id: {identity.hex(' ')}")
    if args.stay or identity != EXPECTED_ID:
        print("No reset sent: the monitor may be in ISP mode. Run `fwtool hdmi reset` to leave it.")
    else:
        try:
            leave_isp(bus)
        except OSError as error:
            print(f"Reset failed ({error}): run `fwtool hdmi reset`.", file=sys.stderr)
            return 1
        print("Reset sent: the monitor restarts.")
    if identity != EXPECTED_ID:
        print(f"Expected {EXPECTED_ID.hex(' ')}: this path does not work.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
