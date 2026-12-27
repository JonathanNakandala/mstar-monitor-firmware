"""Quick disarm: stop the loader taking the free-flash module, inside its 30 s wait.
NEVER RUN ON A MONITOR.

The whole write is one byte, 0xD0, over the fourth byte of the module magic ('D' & 0xD0 = '@').
It only clears bits, so no erase. The frame is 02 37 40 03 d0: one data byte, like every
program of the module sector (layout.MODULE_AREA). One lost or repeated byte then does no harm:
  a byte lost      the chip gets no data byte, or 0x37, which is no command: nothing happens
  02 repeated      programs 03 d0 at TWIN, which must already hold bits that this leaves (checked
                   first; the dump holds zeros there, so nothing can change)
  37 repeated      lands at 0x373740, zero-filled free area: nothing changes
  others           land in the module sector, whose header is being disabled anyway
A byte changed into another value is not covered.

A write halts both processors first, in Dell's order (IspFlash.prepare_write): the 8051 runs from
this flash and must not fetch while it is programmed. After a halt no 0x24 is sent: the 8051 is
released and the user power cycles. `--probe` halts nothing.
"""

import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path

import structlog

from . import gate, identity, layout, module
from .flash import FlashError, id_problem
from .isp import IspFlash

log = structlog.stdlib.get_logger()

TARGET = layout.MODULE_AREA
AT, VALUE = TARGET + 3, 0xD0  # the byte programmed
TWIN = 0x020000 + (AT >> 8)  # where the program lands if the opcode byte is repeated
WRITE_ATTEMPTS = 3
RETRY_DELAY = 0.1

Opener = Callable[[], tuple[IspFlash, Callable[[], None]]]
"""Returns (flash, close), or raises OSError while the monitor's USB device is not there."""


class DisarmError(Exception):
    """The disarm was not confirmed."""


class Outcome(StrEnum):
    DISARMED = "disarmed"
    NOT_ARMED = "not armed, nothing written"
    PROBED = "probed, nothing written"


def harmless_at_twin(held: bytes) -> bool:
    """Whether programming (AT & 0xff, VALUE) over these two bytes would leave them as they are."""
    return held[0] & (AT & 0xFF) == held[0] and held[1] & VALUE == held[1]


def program_byte(flash: IspFlash, address: int) -> None:
    """The only flash write of the quick disarm."""
    if not layout.MODULE_AREA <= address < layout.MODULE_AREA + module.HEADER:
        raise DisarmError(f"refusing to program {address:#x}: outside the module header")
    flash.program_page(address, bytes([VALUE]))


def _check_chip(flash: IspFlash) -> None:
    """The chip answers and is idle. Called before and after every read that a result rests on: a busy
    chip, or a monitor that has left ISP, can answer two reads alike with 00 or FF bytes, which would
    look like a header without the magic."""
    if (identity := flash.identify()) != layout.JEDEC_ID:
        raise FlashError(id_problem(identity))
    if status := flash.status():
        raise FlashError(f"flash status register is {status:#04x}, expected 0x00")


def magic_cleared(header: bytes) -> bool:
    """Positive evidence of a disarmed header: the magic with bits cleared in its last byte only. A
    repeated address byte can program another value than VALUE there; FF or 00 bytes never pass."""
    return (header[:3] == module.MAGIC[:3] and header[3] != module.MAGIC[3]
            and header[3] & module.MAGIC[3] == header[3])


def _agreed_read(flash: IspFlash, address: int, length: int) -> bytes:
    first, second = flash.read(address, length), flash.read(address, length)
    if first != second:
        raise FlashError(f"two reads of {address:#x} differ")
    return first


class _Run:
    def __init__(self, write: bool) -> None:
        self.write = write
        self.writes = 0

    def attempt(self, flash: IspFlash, step) -> Outcome:
        if self.write and flash.halt_cores:  # before anything that leads to the program
            step("halt both processors, enter ISP", flash.prepare_write)
        else:
            step("enter ISP", flash.enter)
        if self.write:
            step("close any open transaction", flash.recover)
        step("flash id and status register", lambda: _check_chip(flash))
        header = step("module header, read twice",
                      lambda: _agreed_read(flash, TARGET, module.HEADER))
        twin = step("check bytes, read twice", lambda: _agreed_read(flash, TWIN, 2))
        step("flash id and status register again", lambda: _check_chip(flash))
        armed = header[:4] == module.MAGIC
        log.info("Module header", armed=armed, first_bytes=header[:8].hex(" "))
        if not self.write:
            return Outcome.PROBED
        if not armed:
            if self.writes and not magic_cleared(header):
                raise FlashError("after the write the magic reads neither armed nor as written")
            return Outcome.DISARMED if self.writes else Outcome.NOT_ARMED
        if not harmless_at_twin(twin):
            raise DisarmError(f"{TWIN:#x} holds {twin.hex()}, which a repeated byte would "
                              "change: nothing written")
        if self.writes == WRITE_ATTEMPTS:
            raise DisarmError(f"the magic is still there after {WRITE_ATTEMPTS} writes")
        self.writes += 1
        step("program one byte", lambda: program_byte(flash, AT))
        after = step("read back, twice", lambda: _agreed_read(flash, TARGET, module.HEADER))
        step("flash id and status register after the write", lambda: _check_chip(flash))
        if after[:4] == module.MAGIC:
            raise FlashError("the magic is unchanged after the write")
        if not magic_cleared(after):
            raise FlashError(f"the magic does not read as written: {after[:4].hex(' ')}")
        return Outcome.DISARMED


def permit(unit: str | None, *, family: str = "dell-up2718q", ledger_dir: Path | None = None) -> None:
    """The ledger gate of a real disarm: the records that installing a module needed."""
    try:
        registry = identity.Registry()
        registry.check_family(family)
        gate.check(unit, ("E0", "E1", "E2"), family=family, chip=registry.profiles[family]["chip"],
                   directory=ledger_dir)
    except (gate.GateError, identity.IdentityRefused) as e:
        raise DisarmError(str(e)) from e


def run(open_flash: Opener, *, write: bool, reset: bool = True, wait: float = 300.0,
        unit: str | None = None, ledger_dir: Path | None = None,
        clock=time.monotonic, sleep=time.sleep) -> Outcome:
    """Wait for the monitor, then disarm (write) or only read and time the steps (not write).
    Retries through USB drops and a chip that does not answer yet, until `wait` seconds pass."""
    task = _Run(write)
    start = clock()
    last = None  # the latest failure, logged only when it changes

    def step(name: str, action):
        begin = clock()
        result = action()
        log.info("Step", step=name, ms=round((clock() - begin) * 1000, 1),
                 at_s=round(clock() - start, 3))
        return result

    log.info("Waiting for the monitor", limit_s=wait)
    while True:
        flash, close = None, None
        try:
            flash, close = open_flash()
            log.info("USB device open", at_s=round(clock() - start, 3))
            if write and getattr(getattr(flash, "transport", None), "simulated", False) is not True:
                permit(unit, ledger_dir=ledger_dir)  # before anything is sent
            outcome = task.attempt(flash, step)
            # Only after a confirmed disarm. A probe, or a monitor with no module, may be one whose earlier
            # write was cut off: a reset would start it from half written flash.
            if reset and outcome is Outcome.DISARMED:
                try:
                    if flash.reset():
                        log.info("Monitor reset", at_s=round(clock() - start, 3))
                    else:
                        log.info("No reset after a halt. Power cycle the monitor")
                except OSError as e:
                    log.warning("Reset not sent. Power cycle the monitor", reason=str(e))
            log.info("Result", outcome=outcome.value, writes=task.writes)
            return outcome
        except (OSError, FlashError) as e:  # TimeoutError is an OSError
            if (reason := str(e)) != last:
                log.info("Not yet", reason=reason, at_s=round(clock() - start, 3))
                last = reason
        finally:
            if flash is not None and flash.halted:
                log.warning("The processors may still be halted. Power cycle the monitor")
            if close:
                close()
        if clock() - start >= wait:
            raise DisarmError(f"gave up after {wait:.0f} s: {last}")
        sleep(RETRY_DELAY)
