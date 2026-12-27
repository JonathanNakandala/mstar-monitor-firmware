"""fwtool's flash operations over a plain I2C bus (write(chip, sub, payload) / read(chip, offset, n)).

Same operations as `fwtool.flash.Flash`, so `fwtool.flasher.Flasher` could
drive it; same wire bytes as `fwtool.isp.IspFlash` for what both do. Differences, on purpose:

- Every program is ONE data byte per command, at every address this module allows. Bytes of 0xFF are skipped.
- A stricter address policy than fwtool.layout alone (`program_refusal`).
- Nothing is retried. A failed or ambiguous transaction raises; the caller recovers and verifies.
- Reads are at most `read_chunk` (16) bytes per I2C read: the DCP read fallback re-sends the offset
  byte as a command in pieces after 16 (read in the firmware).
- The core-halt sequence is delegated to fwtool.isp.IspFlash (public API only), through an adapter
  that needs `bus.read_register(address)`. Plain-I2C register reads were never tried.
"""

import time
from typing import Protocol

from .. import layout
from ..flash import FlashError, Grant
from ..isp import (BRIDGE_CHANNEL, END, ISP_CHANNEL, RDSR_WHILE_ENABLED, READ, RESET, WRITE,
                        IspFlash)

MSTAR = b"MSTAR"  # live over USB, and flashrom mstarddc_spi
READ_CHUNK = 16

# One-byte (or erase-like) chip opcodes that a LOST 0x02 turns the top address byte `a2` into (frame
# `02 a2 a1 a0 d` minus `02` = opcode a2 with 3 more bytes). Derived from ..layout.OPCODE_BLOCKS,
# which comes from the datasheet's command table (fwtool.chipcmds), so the two cannot drift. Programs
# whose a2 is one of these are refused (layout.protected_reason says so too; this keeps the reason
# in this route's own words).
HAZARD_OPCODES = dict(layout.OPCODE_BLOCKS)
PADDING = (layout.PADDING_START, layout.PADDING_END)  # erased PM-bank padding where a repeated 0x02 lands dump, (inferred) harmless


class Bus(Protocol):
    def write(self, chip: int, sub: int, payload: bytes = b"", *, filler: int = 0) -> None: ...

    def read(self, chip: int, offset: int, length: int) -> bytes: ...


def landing_of(address: int) -> int:
    """Where a repeated 0x02 puts the two bytes `a0 d`: frame `02 02 a2 a1 a0 d`, address 02 a2 a1."""
    return 0x020000 | (address >> 8 & 0xFFFF)


def program_refusal(address: int) -> str | None:
    """Why a program at `address` must not be sent over this route, or None."""
    reason = layout.protected_reason(layout.sector_of(address))
    if reason:
        return reason
    if layout.sector_of(address) != layout.MODULE_AREA and address < layout.SAFE_FROM:
        return "below the single-byte-safe area (a repeated 02 lands in code, a lost one can erase)"
    opcode = address >> 16
    if opcode in HAZARD_OPCODES:
        return f"top address byte {opcode:#04x} is a chip command ({HAZARD_OPCODES[opcode]}) (not known)"
    return None


class _Fold:
    """Maps fwtool's ISP messages onto the bus: the first byte becomes the sub-address, and the
    READ (0x11) message is held back to become the read's offset byte (one combined transaction,
    as flashrom sends it)."""

    def __init__(self, bus: Bus, sleep, settle: float) -> None:
        self.bus, self.sleep, self.settle = bus, sleep, settle
        self.read_pending = False

    def write(self, channel: int, data: bytes) -> None:
        if channel == BRIDGE_CHANNEL:
            self.script = data
            return
        if self.read_pending and data != bytes([END]):
            raise ValueError("only a read or END may follow the read command")
        self.read_pending = data == bytes([READ])
        if not self.read_pending:
            try:
                self.bus.write(channel, data[0], data[1:])
            except OSError as first:
                if data != MSTAR:
                    raise
                # A chip already in ISP mode does not acknowledge MSTAR (flashrom does the same).
                try:
                    self.bus.write(channel, END)
                except OSError:
                    raise first from None
            self.sleep(self.settle)

    def read(self, channel: int, length: int) -> bytes:
        if channel == BRIDGE_CHANNEL:
            # fwtool's HID script: [E0 E8 n (59<<1) 10 addr... E1 E8 01 ...]; the address is the
            # bytes between the fifth and the last seven. (not known) how to do this on plain I2C.
            read_register = getattr(self.bus, "read_register", None)
            if read_register is None:
                raise FlashError("register reads over DDC are not proven (not known): no bus.read_register")
            return bytes([read_register(self.script[5:-7])])
        if not self.read_pending:
            raise ValueError("read without a read command")
        self.read_pending = False
        data = self.bus.read(channel, READ, length)
        self.sleep(self.settle)
        return data


class DdcFlash:
    """`fwtool.flash.Flash` over DDC. Not constructed anywhere against a real bus."""

    def __init__(self, bus: Bus, *, sleep=time.sleep, settle: float = 0.01, poll_limit: int = 1500,
                 halt_cores: bool = False, read_chunk: int = READ_CHUNK) -> None:
        if not 0 < read_chunk <= READ_CHUNK:
            raise ValueError("reads over 16 bytes are unproven on this route")
        self.bus, self.sleep, self.poll_limit, self.read_chunk = bus, sleep, poll_limit, read_chunk
        self._fold = _Fold(bus, sleep, settle)
        self._halter = IspFlash(self._fold, poll_limit=poll_limit, sleep=sleep, halt_cores=halt_cores)
        self.halt_cores = halt_cores
        self.grant: Grant | None = None  # emergency repair only (fwtool/emergency.py)

    # -- frames ----------------------------------------------------------------------------

    def _send(self, *data: int | bytes) -> None:
        self._fold.write(ISP_CHANNEL, b"".join(bytes([d]) if isinstance(d, int) else d for d in data))

    def _command(self, command: bytes) -> None:
        self._send(WRITE, command)
        self._send(END)

    def _query(self, command: bytes, length: int) -> bytes:
        self._send(WRITE, command)
        self._send(READ)
        data = self._fold.read(ISP_CHANNEL, length)
        self._send(END)
        if len(data) != length:
            raise FlashError(f"short read: {len(data)} of {length} bytes")
        return data

    # -- Flash protocol --------------------------------------------------------------------

    def enter(self) -> None:
        self._send(MSTAR)
        self._send(END)

    def identify(self) -> bytes:
        return self._query(b"\x9f", 3)

    def status(self, command: bytes = b"\x05") -> int:
        return self._query(command, 1)[0]

    def _wait(self, mask: int, value: int, command: bytes = b"\x05") -> None:
        for _ in range(self.poll_limit):
            if self.status(command) & mask == value:
                return
            self.sleep(0.001)
        raise FlashError(f"flash status never matched mask {mask:#x} value {value:#x}")

    def read(self, address: int, length: int) -> bytes:
        out = bytearray()
        while len(out) < length:
            n = min(self.read_chunk, length - len(out))
            out += self._query(b"\x03" + (address + len(out)).to_bytes(3, "big"), n)
        return bytes(out)

    def read_after(self, filler: bytes, length: int) -> bytes:
        return self._query(b"\x03\x00\x00\x00" + filler, length)

    def _write_command(self, command: bytes) -> None:
        self._wait(0x01, 0x00)
        self._command(b"\x06")
        self._wait(0xFF, 0x02, RDSR_WHILE_ENABLED)  # exactly WEL: not busy, and no protection bit has appeared
        self._command(command)
        self._wait(0x01, 0x00)
        self._command(b"\x04")

    def prepare_write(self) -> None:
        if self.halt_cores:
            self._halter.prepare_write()  # halts, then enters ISP twice
        else:
            self.enter()
            self.enter()

    def recover(self) -> None:
        self._fold.read_pending = False
        self._send(END)
        self._wait(0x01, 0x00)  # WRDI while the chip is busy is ignored
        self._command(b"\x04")

    def erase_sector(self, address: int) -> None:
        if self.grant and not address % layout.SECTOR:
            self.grant.check_erase(address)
        elif address % layout.SECTOR or layout.protected_reason(address):
            raise FlashError(f"refusing to erase {address:#x}")
        self._write_command(b"\x20" + address.to_bytes(3, "big"))  # datasheet 0x20 (not known) on this chip

    def program_page(self, address: int, data: bytes) -> None:
        """One data byte per command. Before the first byte, the bytes a single repeated frame byte
        could program elsewhere must already be 0x00 (or erased padding for a repeated 02)."""
        if not data or len(data) > layout.PAGE - address % layout.PAGE:
            raise FlashError("page program must stay inside one page")
        if self.grant:  # a repair: the normal address policy and stray pre-check do not apply
            self.grant.check_program(address, data)
            if address >> 16 in Grant.ERASE_OPCODE_BANKS:
                length = max(2, len(data.rstrip(b"\xff")))
                self._write_command(b"\x02" + address.to_bytes(3, "big") + data[:length])
                return
        else:
            for at in (address, address + len(data) - 1):
                if reason := program_refusal(at):
                    raise FlashError(f"refusing to program {at:#x}: {reason}")
            self._check_strays(address)
        for at, byte in enumerate(data, address):
            if byte != 0xFF:
                self._write_command(b"\x02" + at.to_bytes(3, "big") + bytes([byte]))

    def strays_of(self, address: int) -> dict[str, int]:
        """The three places a single repeated byte can put the two bytes `a0 d` of a one-byte
        program of `a2 a1 a0` (layout.py, "Frames and the chip"): a repeated 02 (address 02 a2 a1),
        a repeated a2 (a2 a2 a1) and a repeated a1 (a2 a1 a1; always inside the same page)."""
        a2, a1 = address >> 16, address >> 8 & 0xFF
        return {"02": 0x020000 | a2 << 8 | a1, "a2": a2 << 16 | a2 << 8 | a1, "a1": a2 << 16 | a1 << 8 | a1}

    def _check_strays(self, address: int) -> None:
        page = layout.sector_of(address) | address & 0xF00
        for name, at in self.strays_of(address).items():
            if at // layout.PAGE == page // layout.PAGE:
                continue  # inside the target page: program_verified compares the whole page
            for where, byte in zip((at, at + 1), self.read(at, 2)):
                tolerated = byte == 0xFF and name == "02" and PADDING[0] <= where < PADDING[1]
                if byte != 0x00 and not tolerated:
                    raise FlashError(
                        f"{where:#x} (where a repeated {name} byte would program) is {byte:#04x}: "
                        "not zero, not erased padding"
                    )

    def program_verified(self, address: int, data: bytes) -> None:
        """program_page, then compare the WHOLE page with what it must be (its old content with
        `data` programmed in). Catches a stray program inside the page too."""
        page = address - address % layout.PAGE
        before = self.read(page, layout.PAGE)
        self.program_page(address, data)
        expected = bytearray(before)
        for at, byte in enumerate(data, address - page):
            expected[at] &= byte
        if self.read(page, layout.PAGE) != bytes(expected):
            raise FlashError(f"verify failed in the page at {page:#x}")

    def blank_check(self, address: int, length: int) -> bool:
        return self.read(address, length) == b"\xff" * length

    def reset(self) -> bool:
        """True if RESET was sent. After a halt only the release is done (as fwtool.isp does:
        Dell sends no 0x24 after a write); the user power-cycles."""
        if self.halt_cores and self._halter.halted:
            return self._halter.reset()  # releases the 8051 only
        self._send(RESET)
        return True
