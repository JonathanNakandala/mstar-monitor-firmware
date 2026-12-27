"""MStar ISP over the monitor's USB hub bridge.

Framing sources, per method: "live" = run against this monitor by usb_bridge.py;
"binary" = read from Dell's Mac updater (SCALAR/IIC/ISP classes), never run by us;
"datasheet" = MX25L12835F, not used by Dell (inferred to pass through the bridge unchanged).
"""

import os
import time
from typing import Protocol

import structlog

from . import layout
from .flash import FlashError, Grant

log = structlog.stdlib.get_logger()

ISP_CHANNEL = 0x49  # live
DEBUG_CHANNEL = 0x59  # binary: 8-bit 0xB2
BRIDGE_CHANNEL = 0x01  # binary: the hub's I2C script channel used for register reads

WRITE, READ, END, RESET = 0x10, 0x11, 0x12, 0x24  # live (0x10..0x12, 0x24)

# The status poll sent while write enable is set. One flipped bit turns RDSR (05) into WRSR (01), and
# the read clocks then complete a legal two-byte WRSR: a non-volatile write of the status register,
# which fwtool cannot undo. With eight filler bytes the command is too long for WRSR, any erase and
# chip erase. The first is 9F (RDID): if the 05 is lost the chip is asked for its ID. FF is not in the
# datasheet's command table. The rest are FF: a page program that 05 could become (02) goes to
# 0x9fffff, in zero-filled free flash, with FF data. The chip repeats the status for as long as it
# is clocked, so the answer is the same. Never sent to the monitor (not known).
RDSR_WHILE_ENABLED = b"\x05\x9f" + b"\xff" * 7

# Dell's updater (ISP::handler): the halt (ISP::disable_wp, including its two
# enter_isp) and the release (enable_wp_and_reset) run at 100 kHz, erase/program/verify at 400 kHz.
# The calls are; the order from the handler's control flow is (inferred).
DELL_HALT_KHZ, DELL_WORK_KHZ = 100, 400

# The halt, over the debug channel (Dell's updater): the port selections and the registers.
SECOND_CORE_PORT = bytes([0x80, 0x82, 0x85, 0x53, 0x7F, 0x35, 0x71])  # 4-byte addresses
PORT_8051 = bytes([0x80, 0x82, 0x84, 0x51, 0x7F, 0x37, 0x61, 0x35, 0x71])  # 2-byte addresses
SECOND_CORE = (0x100FD7).to_bytes(4, "big")  # bit 7 set: paused
SINGLE_STEP = bytes([WRITE, 0xC0, 0xC1, 0x53])
HALT_8051, HALT_STATUS = (0x426).to_bytes(2, "big"), (0x42A).to_bytes(2, "big")  # status bit 0: halted


class Transport(Protocol):
    def write(self, channel: int, data: bytes) -> None: ...

    def read(self, channel: int, length: int) -> bytes: ...


class HidTransport:
    """The live-verified HID report layer of usb_bridge.py."""

    # The bridge's I2C speed byte. 400 kHz is what was run live; 100 kHz is UNTESTED for ISP.
    SPEEDS = {400: 0x02, 100: 0x00}
    # The deadline of a read is `read_timeout_ms` plus the time `length` bytes take at this rate. It is
    # under a third of the 29 KB/s measured live: 64 KB gets 8 s on top, against about 2.2 s needed.
    SLOWEST_BYTES_PER_S = 8192

    # How long a read listens for reports it did not ask for (usb_bridge.STRICT_QUIET_MS, 20 ms, before
    # the request). "fixed": every read; the first default. "short": a one-byte
    # ISP read (a status poll) that directly follows a clean read only looks at what is already
    # queued. Nothing is outstanding then: every report of the last reply was counted, and the 5 ms
    # listen after it found no other. All other reads, and every read after a failed read or after a
    # report nobody asked for, wait as "fixed" for the rest of the session. The 5 ms listen after the
    # reply, the deadline and the framing checks are the same in both. "short" is the default since
    # it wrote and restored 0xff0000 on the monitor (2 min 34 s against 7 min 42 s).
    READ_WAITS = ("fixed", "short")
    READ_WAIT_ENV = "FWTOOL_USB_READ_WAIT"

    def __init__(self, device, read_timeout_ms: int = 3000, khz: int = 400,
                 read_wait: str | None = None) -> None:
        self.khz = khz
        self.speed = self.SPEEDS[khz]
        from . import usb_bridge

        self._hid = usb_bridge
        self.device = device
        self.read_timeout_ms = read_timeout_ms
        read_wait = read_wait or os.environ.get(self.READ_WAIT_ENV) or "short"
        if read_wait not in self.READ_WAITS:
            raise ValueError(f"unknown USB read wait {read_wait!r}: one of {', '.join(self.READ_WAITS)}")
        self.read_wait = read_wait
        self._quiet = False  # the last read ended clean and nothing was sent that could add a report
        self.short_reads = 0  # reads that skipped the 20 ms

    def open(self) -> None:
        self._send_speed()

    def set_speed(self, khz: int) -> None:
        """Change the bridge's I2C speed. The report is the open report with another speed byte,
        `95 00 <speed>` (HID_PnP::set_busSpeed, 0 = 100 kHz, 2 = 400 kHz;
        the hub's data sheet) from Dell's updater. Never sent to a real hub by us.
        Whether the hub needs a pause afterwards is not in the evidence (not known); none is added."""
        if khz not in self.SPEEDS:
            raise ValueError(f"unknown bus speed {khz} kHz")
        self.khz, self.speed = khz, self.SPEEDS[khz]
        self._send_speed()

    def _send_speed(self) -> None:
        init = bytearray(64)
        init[0], init[2] = self._hid.CMD_OPEN, self.speed
        try:
            self.device.write(bytes([0]) + bytes(init))
        except Exception as e:  # hid.HIDException is not an OSError
            raise OSError(f"USB write failed: {e}") from e

    def write(self, channel: int, data: bytes) -> None:
        try:
            self._hid.report_write(self.device, channel, data)
        except Exception as e:  # hid.HIDException is not an OSError
            raise OSError(f"USB write failed: {e}") from e

    def read(self, channel: int, length: int) -> bytes:
        deadline_ms = self.read_timeout_ms + length * 1000 // self.SLOWEST_BYTES_PER_S
        quiet_ms = self._hid.STRICT_QUIET_MS
        try:
            if self.read_wait == "short" and self._quiet and length == 1 and channel == ISP_CHANNEL:
                if self._hid.drain(self.device, 0):
                    self._fixed_from_now("a report nobody asked for was waiting")
                else:
                    quiet_ms = 0
            self._quiet = False  # until this read has ended clean
            # strict: drains stale input first (a late reply to an abandoned request must not answer
            # this one), refuses surplus bytes or an extra report, never returns a short reply
            data = self._hid.report_read(self.device, channel, length, deadline_ms, strict=True,
                                         quiet_ms=quiet_ms)
        except TimeoutError:
            self._resync()
            raise
        except self._hid.ReadFramingError as e:
            self._resync()
            raise OSError(f"USB read failed: {e}") from e
        except Exception as e:
            self._fixed_from_now("a read failed")
            raise OSError(f"USB read failed: {e}") from e
        self._quiet = True
        self.short_reads += not quiet_ms
        return data

    def _fixed_from_now(self, reason: str) -> None:
        self._quiet = False
        if self.read_wait != "fixed":
            log.warning("USB read wait is fixed for the rest of this session", reason=reason)
            self.read_wait = "fixed"

    def _resync(self) -> None:
        """After a failed read: drain what the bridge still sends. The SPI transaction is closed by
        IspFlash._query (0x12), which comes next; a drain after it is done by the next read."""
        self._fixed_from_now("a read failed")
        try:
            self._hid.drain(self.device, 100)
        except Exception:  # the original error is the one to report
            pass


class IspFlash:
    def __init__(self, transport: Transport, poll_limit: int = 1500,
                 sleep=time.sleep, halt_cores: bool = True, halt_khz: int | None = DELL_HALT_KHZ,
                 work_khz: int = DELL_WORK_KHZ) -> None:
        """`halt_khz`: the bus speed for the halt and the release (Dell: 100), `work_khz` for
        everything between (Dell: 400). Both are used only if the transport has `set_speed`
        and cores are halted. halt_khz=None keeps one speed for the whole session."""
        self.transport = transport
        self.halt_khz, self.work_khz = halt_khz, work_khz
        self.poll_limit = poll_limit
        self.sleep = sleep
        self.halt_cores = halt_cores
        self.locked_span = False  # set by Flasher when Config.locked_span: same classification as the planner
        self.halted = False
        self.grant: Grant | None = None  # emergency repair only (emergency.py)

    # -- ISP and SPI primitives ------------------------------------------------------------

    def _isp(self, *data: int | bytes) -> None:
        payload = b"".join(bytes([d]) if isinstance(d, int) else d for d in data)
        self.transport.write(ISP_CHANNEL, payload)

    def enter(self) -> None:
        self._isp(b"MSTAR")  # live
        self._isp(END)

    def _command(self, command: bytes) -> None:
        self._isp(WRITE, command)  # binary: spi_send_cmd
        self._isp(END)

    def _query(self, command: bytes, length: int) -> bytes:
        self._isp(WRITE, command)  # live: spi_cmd_read / spi_read_at
        self._isp(READ)
        try:
            data = self.transport.read(ISP_CHANNEL, length)
        except (TimeoutError, OSError):
            try:
                self._isp(END)  # best effort: do not leave the SPI transaction (chip select) open
            except OSError:
                pass
            raise
        self._isp(END)
        if len(data) != length:
            raise FlashError(f"short read: {len(data)} of {length} bytes")
        return data

    def identify(self) -> bytes:
        return self._query(b"\x9f", 3)  # live

    def status(self, command: bytes = b"\x05") -> int:
        return self._query(command, 1)[0]  # binary: spi_wait_ready

    def read_security_register(self) -> int:
        """RDSCUR (0x2B): one byte, bit 7 is WPSEL. Read only. Datasheet 9-31-x; not run on the
        monitor (not known). It would settle whether the advanced protection commands are active."""
        return self._query(b"\x2b", 1)[0]

    def read_sfdp(self, address: int, length: int) -> bytes:
        """RDSFDP (0x5A): `5A a2 a1 a0 dummy`, then data. Read only; not run on the monitor (not known)."""
        if not 0 <= address < 0x100 or not 1 <= length <= 0x100 - address:
            raise FlashError("SFDP is 256 bytes: read inside 0x00-0xFF")
        return self._query(b"\x5a" + address.to_bytes(3, "big") + b"\x00", length)

    def _wait(self, mask: int, value: int, command: bytes = b"\x05") -> None:
        for _ in range(self.poll_limit):
            if self.status(command) & mask == value:
                return
            self.sleep(0.001)
        raise FlashError(f"flash status never matched mask {mask:#x} value {value:#x}")

    def read(self, address: int, length: int) -> bytes:
        return self._query(b"\x03" + address.to_bytes(3, "big"), length)  # live

    def read_after(self, filler: bytes, length: int) -> bytes:
        """A read of address 0 with `filler` clocked out after the address. The chip returns the
        bytes from len(filler) on, so the reply shows how many bytes arrived. Writes nothing.
        That the bridge behaves so is inferred, never tried."""
        return self._query(b"\x03\x00\x00\x00" + filler, length)

    def _write_command(self, command: bytes) -> None:
        self._wait(0x01, 0x00)
        self._command(b"\x06")  # binary: write enable
        self._wait(0xFF, 0x02, RDSR_WHILE_ENABLED)  # exactly WEL: not busy, and no protection bit has appeared
        self._command(command)
        self._wait(0x01, 0x00)  # Dell's spi_program omits this wait; we do not
        self._command(b"\x04")  # binary: write disable

    def recover(self) -> None:
        """Close any half-sent transaction, wait for WIP to clear, then drop write enable. The wait
        comes first: WRDI while a program or erase is running is ignored by the chip."""
        self._isp(END)
        self._wait(0x01, 0x00)
        self._command(b"\x04")

    def erase_sector(self, address: int) -> None:
        if self.grant and not address % layout.SECTOR:
            self.grant.check_erase(address)
        elif address % layout.SECTOR or layout.protected_reason(address, locked_span=self.locked_span):
            raise FlashError(f"refusing to erase {address:#x}")
        # datasheet: 0x20 4 KB erase. Same framing as Dell's 0xD8, which is binary-verified.
        self._write_command(b"\x20" + address.to_bytes(3, "big"))

    supports_full_pages = True

    def program_page(self, address: int, data: bytes, *, full: bool = False) -> None:
        """Program `data` (inside one page). One data byte per command where a lost or repeated
        byte must not reach firmware (layout.py, "Frames and the chip"). `full=True` asks for one
        command for the page, and is honoured only where layout.full_page_refusal allows it and the
        data has at least two bytes to program; the caller has checked the images (flasher.fast_page_ok)."""
        if not data or len(data) > layout.PAGE - address % layout.PAGE:
            raise FlashError("page program must stay inside one page")
        if self.grant:
            self.grant.check_program(address, data)
            if address >> 16 in Grant.ERASE_OPCODE_BANKS:
                self._program(address, data[: max(2, len(data.rstrip(b"\xff")))])
                return
        elif layout.protected_reason(layout.sector_of(address), locked_span=self.locked_span):
            raise FlashError(f"refusing to program {address:#x}")
        if full:
            data = data.rstrip(b"\xff")  # trailing FF programs nothing; a shorter frame lands less
            if len(data) >= layout.FAST_MIN_BYTES:
                if reason := layout.full_page_refusal(address, len(data)):
                    raise FlashError(f"refusing a full-page program at {address:#x}: {reason}")
                self._program(address, data)
                return
            data = data or b"\xff"
        if (layout.sector_of(address) in layout.MODULE_AREAS or address >= layout.SAFE_FROM
                or layout.landing_hazard(address)):
            # One byte per command. Below SAFE_FROM this is the landing-page guard: a full-page frame that
            # loses its a2 byte programs page 0 of block a1, so where that page is refused or locked no
            # page frame is sent (a lost a2 then leaves no data).
            for at, byte in enumerate(data, address):
                if byte != 0xFF:
                    self._program(at, bytes([byte]))
        else:
            self._program(address, data)

    def _program(self, address: int, data: bytes) -> None:
        self._write_command(b"\x02" + address.to_bytes(3, "big") + data)  # binary: spi_program

    # -- the debug channel: what Dell does before writing (ISP::disable_wp), all "binary" ---

    def _debug(self, *payloads: bytes) -> None:
        for payload in payloads:
            self.transport.write(DEBUG_CHANNEL, payload)

    def _enter_debug(self) -> None:
        self._debug(b"SERDB")

    def _exit_debug(self) -> None:
        self._debug(b"\x34", b"\x45")

    def _bus_config(self, codes: bytes) -> None:
        self._debug(*(bytes([c]) for c in codes))

    def _read_register(self, address: bytes) -> int:
        """read_mstar_reg (2-byte address) or read_mstar_reg_r2 (4-byte address)."""
        script = bytes([0xE0, 0xE8, len(address) + 2, DEBUG_CHANNEL << 1, WRITE]) + address
        script += bytes([0xE1, 0xE8, 0x01, (DEBUG_CHANNEL << 1) | 1, 0xE9, 0x01, 0xE2])
        self.transport.write(BRIDGE_CHANNEL, script)
        if len(data := self.transport.read(BRIDGE_CHANNEL, 1)) != 1:
            raise FlashError(f"register read returned {len(data)} bytes, not 1")
        return data[0]

    def _write_register(self, address: bytes, value: int) -> None:
        self._debug(bytes([WRITE]) + address + bytes([value]))

    def _pause_second_core(self) -> None:
        register = SECOND_CORE
        for _ in range(200):
            self._exit_debug()
            self._enter_debug()
            self._bus_config(SECOND_CORE_PORT)
            self._write_register(register, self._read_register(register) | 0x80)
            value = self._read_register(register)
            self._exit_debug()
            if value & 0x80:
                return
        raise FlashError("could not pause the second core")

    def _single_step_8051(self) -> None:
        r426, r428, r42a = HALT_8051, (0x428).to_bytes(2, "big"), HALT_STATUS
        for _ in range(200):
            self._enter_debug()
            self._debug(SINGLE_STEP)
            self._bus_config(PORT_8051)
            self._write_register(r426, self._read_register(r426) | 0x01)
            self._write_register(r428, self._read_register(r428) & 0xFE)
            if self._read_register(r42a) & 0x01:
                return
        raise FlashError("could not halt the 8051")

    def _check_still_halted(self) -> None:
        """Read both halts back after ISP entry, before anything is erased: a monitor that restarted
        since the halt runs both processors and would still take the flash commands. Writes no
        register. The 8051 is read last, so that it is its state after the port changes.
        That the debug channel answers in ISP is not proven on this monitor (not known): Dell's release reads
        it after the writes, a sibling monitor's tool halts in ISP. No answer refuses."""
        self._exit_debug()
        self._enter_debug()
        self._bus_config(SECOND_CORE_PORT)
        second = self._read_register(SECOND_CORE)
        self._exit_debug()
        self._enter_debug()
        self._debug(SINGLE_STEP)
        self._bus_config(PORT_8051)  # left selected, as release() expects
        first = self._read_register(HALT_STATUS)
        seen = f"(registers read {second:#04x} and {first:#04x})"
        if second == first == 0xFF:  # a line nothing drives; one FF alone is judged by its bit
            raise FlashError(f"the debug channel does not answer in ISP {seen}: cannot tell that the "
                             "processors are halted. Nothing was erased or programmed")
        if running := [name for name, halted in (("second core", second & 0x80), ("8051", first & 0x01))
                       if not halted]:
            raise FlashError(f"after entering ISP the {' and the '.join(running)} reports running {seen}: the "
                             "monitor may have restarted. Nothing was erased or programmed")

    def prepare_write(self) -> None:
        """Dell's order: halt both cores over the debug channel, then enter ISP. Its
        status-register write is left out: ours reads 0x00, and the flasher refuses to write
        otherwise. halt_cores=False is for a monitor that does not boot, if the halts fail."""
        if self.halt_cores:
            self.halted = True
            self._speed(self.halt_khz)
            self._pause_second_core()
            self._single_step_8051()
            self.enter()
            self.enter()
            self._check_still_halted()  # at the halt speed: it is debug-port traffic
            if self.halt_khz is not None:
                self._speed(self.work_khz)
            return
        self.enter()
        self.enter()

    def _speed(self, khz: int | None) -> None:
        """Switch the bridge speed where the transport can; a fake without set_speed is skipped."""
        if khz is not None and (set_speed := getattr(self.transport, "set_speed", None)):
            set_speed(khz)

    def _release_8051(self) -> None:
        """The start of Dell's ISP::enable_wp_and_reset ("binary")."""
        r426, r428, r42a = (a.to_bytes(2, "big") for a in (0x426, 0x428, 0x42A))
        for _ in range(15):
            self._write_register(r426, self._read_register(r426) & 0xFE)
            self._write_register(r428, self._read_register(r428) & 0xFE)
            if not self._read_register(r42a) & 0x01:
                break
        else:
            raise FlashError("could not release the 8051")
        self._debug(bytes([WRITE, 0xC0, 0xC1, 0xFF]))
        self._exit_debug()

    def release(self) -> bool:
        """After a write session: release the 8051 as Dell's enable_wp_and_reset does, and stop.
        Dell never sends 0x24 : the user power-cycles. Returns whether
        the 8051 was released. A failed release is logged, not raised: the chip is verified."""
        if not self.halted:
            return False
        self.halted = False
        try:
            self._speed(self.halt_khz)
            self._release_8051()
        except (FlashError, OSError) as e:
            log.warning("Could not release the 8051", reason=str(e))
            return False
        return True

    def reset(self) -> bool:
        """Leave ISP. Returns True if 0x24 was sent. Only for a session that halted nothing
        (0x24 was seen to reboot the monitor in read-only sessions [L]). After a halt it only
        releases and returns False, like Dell: 0x24 after halt and release was never done
        by anyone here (not known). The user must power-cycle."""
        if self.halted:
            self.release()
            return False
        self._isp(RESET)  # live. Restarts the scaler.
        return True
