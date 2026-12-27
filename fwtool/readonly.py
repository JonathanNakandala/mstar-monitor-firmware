"""Reading the flash of a running, healthy monitor over USB: a fence that lets nothing but reads through, and a session
that always lets the monitor leave programming mode.

`ReadOnlyDevice` sits between everything and the USB handle, so no code path can send anything that is not on the list
below. A frame split over several reports is held back until it is complete and checked: a refused frame sends nothing.

Allowed: the bus-speed report; on channel 0x49 only: "MSTAR", 0x11, 0x12, 0x24, and the flash commands 9F (id), 05 (read
status, plain or in fwtool's long form) and 03 (read). No write enable (06) is ever sent, so the chip refuses erase,
program and status write even if a damaged frame looked like one. The channels that halt the processors are refused.
"""

import signal
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from . import layout, model, usb_bridge
from .flash import FlashError, id_problem
from .isp import RDSR_WHILE_ENABLED, HidTransport, IspFlash

CHANNEL = 0x49
# Filler bytes of a long read frame: NOP, READ, RDSR, RDCR. A frame cut on the way that made one of them a first byte
# would still change nothing.
SAFE_FILLER = frozenset({0x00, 0x03, 0x05, 0x15})
MAX_FILLER = 256
FIXED = frozenset({b"MSTAR", b"\x11", b"\x12", b"\x24", b"\x10\x9f", b"\x10\x05", b"\x10" + RDSR_WHILE_ENABLED})


class ForbiddenCommand(BaseException):
    """Something tried to send a frame that is not on the read-only list. Not an Exception on purpose: no retry or
    `except Exception` on the way may swallow it."""


class NotReadable(Exception):
    """The flash cannot be read now."""


def check_payload(payload: bytes) -> None:
    if payload in FIXED:
        return
    if payload[:2] == b"\x10\x03" and 5 <= len(payload) <= 5 + MAX_FILLER and SAFE_FILLER.issuperset(payload[5:]):
        return
    raise ForbiddenCommand(f"refused: not a read-only frame ({len(payload)} bytes, starts {payload[:2].hex()})")


class ReadOnlyDevice:
    """Wraps a USB handle (hid.Device, or fake.SimDevice)."""

    def __init__(self, device) -> None:
        self._device = device
        self._held: list[bytes] = []
        self._payload = bytearray()

    def abort(self) -> None:
        """Forget a frame that was never completed."""
        self._held, self._payload = [], bytearray()

    def write(self, data: bytes):
        data = bytes(data)
        if len(data) != 65 or data[0]:
            raise ForbiddenCommand("refused: not a 64-byte unnumbered report")
        command = data[1]
        if command == usb_bridge.CMD_WRITE:
            return self._write_chunk(data)
        if self._held:
            raise ForbiddenCommand("refused: a report in the middle of a split frame")
        if command == usb_bridge.CMD_OPEN and data[2] == 0 and data[3] in (0x00, 0x02) and not any(data[4:]):
            return self._device.write(data)
        if (command == usb_bridge.CMD_READ_REQ and data[2] == CHANNEL
                and 0 < int.from_bytes(data[3:7], "little") <= 0x10000):
            return self._device.write(data)
        raise ForbiddenCommand(f"refused: report {command:#04x} on channel {data[2]:#04x}")

    def _write_chunk(self, data: bytes):
        channel, count, more = data[2], data[3], data[4]
        if channel != CHANNEL or count > 60 or more not in (0x00, 0xFF) or any(data[5 + count :]):
            self.abort()
            raise ForbiddenCommand(f"refused: write report on channel {channel:#04x}")
        self._held.append(data)
        self._payload += data[5 : 5 + count]
        if more:
            if len(self._payload) > 5 + MAX_FILLER:
                self.abort()
                raise ForbiddenCommand("refused: frame too long")
            return len(data)
        held, payload = self._held, bytes(self._payload)
        self.abort()
        check_payload(payload)
        for report in held:
            self._device.write(report)
        return len(data)

    def read(self, size: int, timeout: int | None = None):
        return self._device.read(size, timeout=timeout)

    def close(self) -> None:
        self._device.close()


@contextmanager
def signals_as_interrupt() -> Iterator[None]:
    """`kill` and a closed terminal end the work like Ctrl-C, so that the way out is taken."""
    def handler(number, _frame) -> None:
        raise KeyboardInterrupt(signal.Signals(number).name)

    old = {}
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            try:
                old[name] = signal.signal(getattr(signal, name), handler)
            except ValueError:  # not in the main thread
                pass
    try:
        yield
    finally:
        for name, before in old.items():
            signal.signal(getattr(signal, name), before)


@contextmanager
def undisturbed() -> Iterator[None]:
    """A second Ctrl-C must not cut the way out short."""
    try:
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
    except ValueError:
        yield
        return
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, old)


class Reading:
    """An open read-only session. `hold`: why the monitor must NOT be restarted at the end (the flash would not start
    it, or was not looked at yet). None: it is reset on every way out."""

    def __init__(self, flash: IspFlash, hold: str | None) -> None:
        self.flash, self.hold = flash, hold

    def read(self, address: int, length: int) -> bytes:
        return read_sure(self.flash, address, length)


def _leave(device: ReadOnlyDevice, reopen: Callable[[], object] | None, sleep,
           reset: bool) -> tuple[ReadOnlyDevice, str | None]:
    """End any open command and, with `reset`, restart the monitor. Returns the device in use and what went wrong."""
    problem = None
    for attempt in range(4 if reopen else 1):
        try:
            if attempt:
                sleep(3.0)  # the hub can drop off USB for a moment
                try:
                    device.close()
                except Exception:
                    pass
                device = ReadOnlyDevice(reopen())
            device.abort()
            usb_bridge.report_write(device, CHANNEL, b"\x12")
            if reset:
                usb_bridge.report_write(device, CHANNEL, b"\x24")
            return device, None
        except Exception as e:  # the USB library raises its own types
            problem = str(e) or type(e).__name__
    return device, problem


STUCK = ("THE MONITOR MAY STILL BE IN PROGRAMMING MODE. Keep the USB cable in and run `fwtool wake --unit LABEL`. "
         "Taking the mains away alone did not end programming mode once.")


@contextmanager
def session(device, *, reopen: Callable[[], object] | None = None, sleep=time.sleep, hold: str | None = None,
            say=lambda text: print(text, file=sys.stderr, flush=True), read_timeout_ms: int = 3000) -> Iterator[Reading]:
    """Programming mode for reading. On every way out the monitor is reset, so that it restarts, unless `hold` is set;
    then the device is closed. Never use this on a chip that may hold a half finished write (health.py): the reset
    would start it."""
    fenced, reading = ReadOnlyDevice(device), None
    with signals_as_interrupt():
        try:
            transport = HidTransport(fenced, read_timeout_ms=read_timeout_ms)
            transport.open()
            flash = IspFlash(transport, halt_cores=False)
            reading = Reading(flash, hold)
            flash.enter()
            flash.enter()
            identity, status = flash.identify(), flash.status()
            if identity != layout.JEDEC_ID:
                raise NotReadable(id_problem(identity))
            if status:
                raise NotReadable(f"the flash status register reads {status:#04x}, not 0x00")
            yield reading
        finally:
            with undisturbed():
                why = reading.hold if reading else hold
                fenced, problem = _leave(fenced, reopen, sleep, reset=why is None)
                try:
                    fenced.close()
                except Exception:
                    pass
                if why is not None:
                    say(f"The monitor was NOT restarted: {why}.")
                elif problem:
                    say(f"The reset could not be sent ({problem}). {STUCK}")


def read_sure(flash, address: int, length: int, tries: int = 4) -> bytes:
    """A read; repeated after a failure of the link."""
    for attempt in range(1, tries + 1):
        try:
            return flash.read(address, length)
        except (TimeoutError, FlashError, OSError):
            if attempt == tries:
                raise
    raise AssertionError("unreachable")


def connected(simulate=None, *, hold: str | None = None):
    """A read-only session with the one connected monitor, after it said that it is a UP2718Q. `simulate`: a file that a
    simulated monitor holds. It is never changed."""
    if simulate is not None:
        from .fake import FakeBridge, SimMonitor

        device = SimMonitor(FakeBridge(simulate.read_bytes()))
        model.confirm(device, sleep=lambda _seconds: None)
        return session(device, hold=hold, sleep=lambda _seconds: None, read_timeout_ms=5)
    return session(model.open_confirmed(), hold=hold, reopen=usb_bridge.open_device)
