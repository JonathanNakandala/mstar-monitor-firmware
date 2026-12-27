"""A simulated SPI NOR chip behind a simulated ISP bridge, with fault injection.

Used by the tests and by `--simulate`. It models NOR behaviour (erase sets bits, program only
clears them, write enable is needed) and the framing isp.py sends.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from . import chipcmds, layout
from .isp import BRIDGE_CHANNEL, DEBUG_CHANNEL, END, ISP_CHANNEL, READ, RESET, WRITE


class PowerLost(OSError):
    """The monitor or the cable went away. The fake stays dead until reconnect()."""


@dataclass
class Faults:
    """Counts are of erase and program operations, from 1."""

    power_loss_at: int = 0  # that operation is half done, then PowerLost
    usb_drop_at: int = 0  # that transport write raises TimeoutError (counts all writes)
    corrupt_program: dict[int, int] = field(default_factory=dict)  # page address -> times
    corrupt_read: dict[int, int] = field(default_factory=dict)  # read start address -> times
    stuck_erase: set[int] = field(default_factory=set)  # sectors that stay as they are
    flaky_read: set[int] = field(default_factory=set)  # byte addresses that read differently


@dataclass
class TimingModel:
    """Simulated seconds per chip operation. Every value is UNMEASURED: the defaults are zero, so
    the simulated clock never moves unless a test sets values. """

    erase_s: float = 0.0  # one 4 KiB sector erase
    program_s: float = 0.0  # one page program
    read_s_per_kib: float = 0.0  # reading, per KiB returned
    command_s: float = 0.0  # every other SPI command (WREN, RDSR, RDID, ...)
    erase_slow: dict[int, float] = field(default_factory=dict)  # sector -> multiplier (a hang)
    program_slow: dict[int, float] = field(default_factory=dict)  # page address -> multiplier


@dataclass
class IspModel:
    """What the bridge does when the ISP is entered again after a power loss. UNMEASURED."""

    reentry_failures_after_power_loss: int = 0  # next N "MSTAR" entries after a loss do nothing


@dataclass(frozen=True)
class ChipProfile:
    """Chip identity for one family. `None` means unmeasured: the Dell default is used."""

    jedec: bytes | None = None
    size: int | None = None  # bytes; None = the size of the image given to the fake


# What each erase command clears (opcode + address, or the opcode alone for chip erase). fwtool only
# sends 0x20; Dell's updater sends 0xD8. A lost byte can turn a program into any of them, so the fake
# acts on all, as the chip would, and still lists those fwtool never sends in `hazards`.
ERASE_SPANS = {0x20: layout.SECTOR, 0x52: 0x8000, 0xD8: 0x10000}
CHIP_ERASE = (0x60, 0xC7)

# Only the Dell chip id is a measured value. The other families stay unmeasured (not known).
CHIP_PROFILES: dict[str, ChipProfile] = {
    "dell-up2718q": ChipProfile(jedec=layout.JEDEC_ID, size=None),
}


class FakeBridge:
    simulated = True  # the flasher writes layout.SIM_MODULE_AREA only over a transport that says so

    def __init__(self, image: bytes, faults: Faults | None = None, *,
                 timing: TimingModel | None = None, isp: IspModel | None = None,
                 chip: ChipProfile | str | None = None) -> None:
        if isinstance(chip, str):
            chip = CHIP_PROFILES.get(chip, ChipProfile())
        chip = chip or ChipProfile()
        if chip.size is not None and chip.size > len(image):
            image = bytes(image) + b"\xff" * (chip.size - len(image))
        self.memory = bytearray(image)
        self.faults = faults or Faults()
        self.timing = timing or TimingModel()
        self.isp_model = isp or IspModel()
        self.clock = 0.0  # simulated seconds since construction
        self.op_times: list[tuple[str, int, float]] = []  # (kind, address, seconds)
        self.reentry_refusals = 0  # entries refused so far after a power loss
        self._reentry_to_refuse = 0
        self.erased: list[int] = []
        self.programmed: list[int] = []
        self.resets = 0
        self.operations = 0
        self.writes = 0
        self.flips = 0
        self.status_register = 0
        self.dead = False
        self.jedec = chip.jedec or layout.JEDEC_ID
        self.size = len(self.memory)
        self.registers: dict[int, int] = {}
        self.security_register = 0x00  # RDSCUR; what this chip holds was never read (not known)
        self.sfdp = bytes(256)  # RDSFDP table
        self.speeds: list[int] = []  # every set_speed(khz), in order
        self.hazards: list[int] = []  # opcodes of hazardous chip commands the chip would act on
        self._power_on()

    def set_speed(self, khz: int) -> None:
        self.speeds.append(khz)

    def reconnect(self) -> None:
        """Power back on. The one-off faults are spent."""
        self.faults.power_loss_at = 0
        self.faults.usb_drop_at = 0
        self._power_on()

    def _power_on(self) -> None:
        self.dead = False
        self.in_isp = False
        self.pending = b""
        self.reply = b""
        self.wel = False

    # -- transport -------------------------------------------------------------------------

    def write(self, channel: int, data: bytes) -> None:
        if self.dead:
            raise PowerLost("device is gone")
        self.writes += 1
        if self.writes == self.faults.usb_drop_at:
            raise TimeoutError("simulated USB drop")
        if channel == ISP_CHANNEL:
            self._isp(data)
        elif channel == DEBUG_CHANNEL:
            self._debug(data)
        elif channel == BRIDGE_CHANNEL:
            address = int.from_bytes(data[5:-7], "big")
            self.reply = bytes([self.registers.get(address, 0)])

    def read(self, channel: int, length: int) -> bytes:
        if self.dead:
            raise PowerLost("device is gone")
        out, self.reply = self.reply[:length], b""
        return out

    def _debug(self, data: bytes) -> None:
        if len(data) in (4, 6) and data[0] == WRITE:
            address = int.from_bytes(data[1:-1], "big")
            self.registers[address] = data[-1]
            if address == 0x426:  # the fake's halt status follows the request
                self.registers[0x42A] = data[-1] & 0x01

    # -- SPI -------------------------------------------------------------------------------

    def _isp(self, data: bytes) -> None:
        if data == b"MSTAR":
            if self._reentry_to_refuse > 0:
                self._reentry_to_refuse -= 1
                self.reentry_refusals += 1
                return
            self.in_isp = True
            self.pending = b""
        elif data == bytes([RESET]):
            self.resets += 1
            self.in_isp = False
        elif data == bytes([END]):
            if self.pending:
                self._execute(self.pending)
            self.pending = b""
        elif data[0] == WRITE:
            self.pending += data[1:]  # chip select stays low until END
        elif data == bytes([READ]) and self.in_isp:
            self.reply = self._answer(self.pending)
            self._tick_read(self.pending, len(self.reply))
            self.pending = b""

    # Commands fwtool sends on purpose. Erase (20) and program (02) are judged by where they land,
    # which the memory comparisons of the tests do; every other listed command that is not quiet is
    # a hazard (chipcmds), whatever the write-enable state.
    INTENDED = frozenset({0x03, 0x04, 0x05, 0x06, 0x20, 0x02, 0x9F})

    def _note(self, command: bytes) -> None:
        """Record `command` if the chip would act on it as a hazardous command: a listed opcode
        that is not quiet, at a length the datasheet lets it run at, or an unlisted erase alias
        or a kept-though-quiet one (chipcmds)."""
        if not command:
            return
        opcode = command[0]
        if opcode in self.INTENDED:
            return
        spec = chipcmds.COMMANDS.get(opcode)
        if spec is None:
            hazard = opcode in chipcmds.UNLISTED_ERASE_ALIASES
        else:
            fits = spec.low <= len(command) and (spec.high is None or len(command) <= spec.high)
            quiet = spec.effect in (chipcmds.Effect.QUIET, chipcmds.Effect.PROGRAM)
            hazard = (fits and not quiet) or opcode in chipcmds.KEPT_THOUGH_QUIET
        if hazard:
            self.hazards.append(opcode)

    def _answer(self, command: bytes) -> bytes:
        self._note(command)
        if command == b"\x9f":
            return self.jedec
        if command[:1] == b"\x05":
            return bytes([self.status_register | (0x02 if self.wel else 0)])
        if command == b"\x2b":
            return bytes([self.security_register])
        if command[:1] == b"\x5a" and len(command) == 5:  # 5A a2 a1 a0 dummy
            return self.sfdp[int.from_bytes(command[1:4], "big"):]
        if command[:1] != b"\x03" or len(command) < 4:
            return b""
        # Bytes sent after the address clock out data that nobody reads.
        address = int.from_bytes(command[1:4], "big") + len(command) - 4
        # The length is not part of the command; the transport read truncates.
        out = bytearray(self.memory[address : address + 0x10000])
        if self.faults.corrupt_read.get(address, 0) > 0:
            self.faults.corrupt_read[address] -= 1
            out[0] ^= 0x01
        for weak in self.faults.flaky_read:
            if address <= weak < address + len(out):
                self.flips += 1
                out[weak - address] ^= self.flips % 255 + 1
        return bytes(out)

    def _execute(self, command: bytes) -> None:
        opcode = command[0]
        self._note(command)
        # Datasheet: a command whose chip select rises at the wrong length is not executed.
        if command == b"\x06":
            self.wel = True
        elif command == b"\x04":
            self.wel = False
        elif self.wel and self.in_isp:
            if opcode == 0x01 and len(command) in (2, 3):
                self.wel = False  # WIP and WEL are not writable
                self.status_register = command[1] & ~0x03
            elif opcode in ERASE_SPANS and len(command) == 4:
                span = ERASE_SPANS[opcode]
                address = int.from_bytes(command[1:4], "big")
                self._operate("erase", address, lambda half: self._erase_span(address - address % span, span, half))
            elif opcode in CHIP_ERASE and len(command) == 1:
                self._operate("erase", 0, lambda half: self._erase_span(0, self.size, half))
            elif opcode == 0x02 and len(command) > 4:
                address = int.from_bytes(command[1:4], "big")
                self._operate("program", address, lambda half: self._program(address, command[4:], half))

    def _operate(self, kind: str, address: int, run: Callable[[bool], None]) -> None:
        """One erase or program: it takes the write enable, and may be the one power is lost in."""
        self.wel = False
        self.operations += 1
        half = self.operations == self.faults.power_loss_at
        run(half)
        self._tick(kind, address, half)
        if half:
            self.dead = True
            self._reentry_to_refuse = self.isp_model.reentry_failures_after_power_loss
            raise PowerLost("simulated power loss")

    def _tick(self, kind: str, address: int, half: bool) -> None:
        t = self.timing
        if kind == "erase":
            seconds = t.erase_s * t.erase_slow.get(address - address % layout.SECTOR, 1.0)
        else:
            seconds = t.program_s * t.program_slow.get(address - address % layout.PAGE, 1.0)
        seconds = seconds / 2 if half else seconds
        self.clock += seconds
        self.op_times.append((kind, address, seconds))

    def _tick_read(self, command: bytes, length: int) -> None:
        if command[:1] == b"\x03":
            self.clock += self.timing.read_s_per_kib * min(length, 0x10000) / 1024
        else:
            self.clock += self.timing.command_s

    def _erase_span(self, start: int, span: int, half: bool) -> None:
        """A block or chip erase is `_erase` on each 4 KB sector; cut by power loss, only the first half."""
        if span == layout.SECTOR:
            self._erase(start, half)
            return
        end = min(start + (span // 2 if half else span), self.size)
        for sector in range(start, end, layout.SECTOR):
            self._erase(sector, False)

    def _erase(self, sector: int, half: bool) -> None:
        self.erased.append(sector)
        if sector not in self.faults.stuck_erase:
            size = layout.SECTOR // 2 if half else layout.SECTOR
            self.memory[sector : sector + size] = b"\xff" * size

    def _program(self, address: int, data: bytes, half: bool) -> None:
        self.programmed.append(address)
        data = bytearray(data[: len(data) // 2] if half else data)
        if self.faults.corrupt_program.get(address, 0) > 0 and data:
            self.faults.corrupt_program[address] -= 1
            data[0] &= data[0] - 1 if data[0] else 0
        for i, byte in enumerate(data):
            page = address - address % layout.PAGE
            at = page + (address - page + i) % layout.PAGE  # NOR wraps inside the page
            self.memory[at] &= byte


class ChipBridge(FakeBridge):
    """FakeBridge that keeps a list of what was erased and programmed, and of the hazardous opcodes sent."""

    def __init__(self, image: bytes, faults: Faults | None = None, **kw) -> None:
        super().__init__(image, faults, **kw)
        self.ops: list[tuple[str, int, bytes]] = []  # ("erase" | "program", address, data)

    @property
    def unwanted(self) -> list[int]:
        return self.hazards

    def _erase(self, sector: int, half: bool) -> None:
        self.ops.append(("erase", sector, b""))
        super()._erase(sector, half)

    def _program(self, address: int, data: bytes, half: bool) -> None:
        self.ops.append(("program", address, bytes(data)))
        super()._program(address, data, half)


class SimDevice:
    """Looks like hid.Device and has a FakeBridge behind it, so that the real USB framing is used. `alter(payload)` changes
    a frame on its way to the chip; `answer(data)` changes a reply, or drops it (None)."""

    def __init__(self, bridge: FakeBridge, alter=None, answer=None) -> None:
        self.bridge, self.alter, self.answer = bridge, alter, answer
        self.payload = bytearray()
        self.replies: list[bytes] = []
        self.sent: list[bytes] = []  # complete frames, in order
        self.closed = False

    def write(self, data: bytes) -> int:
        command = data[1]
        if command == 0x92:
            self.payload += data[5 : 5 + data[3]]
            if not data[4]:
                payload, self.payload = bytes(self.payload), bytearray()
                self.sent.append(payload)
                self._frame(data[2], self.alter(payload) if self.alter else payload)
        elif command == 0x93:
            got = self._reply(data[2], int.from_bytes(data[3:7], "little"))
            if self.answer:
                got = self.answer(got)
            for at in range(0, len(got or b""), 60):
                chunk = got[at : at + 60]
                self.replies.append(bytes([0x94, data[2], len(chunk), 0]) + chunk.ljust(60, b"\0"))
        return len(data)

    def _frame(self, channel: int, payload: bytes) -> None:
        self.bridge.write(channel, payload)

    def _reply(self, channel: int, length: int) -> bytes:
        return self.bridge.read(channel, length)

    def read(self, size: int, timeout: int | None = None) -> bytes:
        return self.replies.pop(0) if self.replies else b""

    def close(self) -> None:
        self.closed = True


class SimMonitor(SimDevice):
    """A SimDevice that also answers the read-only DDC/CI questions of model.py while it is not in programming mode.
    The form of the capability answer follows the firmware; it was never seen on the real monitor."""

    def __init__(self, bridge: FakeBridge, *, number: int = 0x2902,
                 capabilities: bytes = b"(prot(monitor)type(LCD)model(UP2718Q)cmds(01 02 03 07 0C E3 F3))", **kw) -> None:
        super().__init__(bridge, **kw)
        self.number, self.text = number, capabilities
        self.asked = b""

    def _frame(self, channel: int, payload: bytes) -> None:
        if channel != 0x37:
            return super()._frame(channel, payload)
        self.asked = payload[2:-1]

    def _reply(self, channel: int, length: int) -> bytes:
        if channel != 0x37:
            return super()._reply(channel, length)
        if self.bridge.in_isp or self.bridge.dead:
            return b""
        if self.asked == b"\x01\xc9":
            body = bytes([2, 0, 0xC9, 0, 0xFF, 0xFF]) + self.number.to_bytes(2, "big")
        elif self.asked[:1] == b"\xf3" and len(self.asked) == 3:
            at = int.from_bytes(self.asked[1:], "big")
            body = b"\xe3" + self.asked[1:] + self.text[at : at + 32]
        else:
            return b""
        out = bytes([0x6E, 0x80 | len(body)]) + body
        check = 0x50
        for b in out:
            check ^= b
        return (out + bytes([check])).ljust(length, b"\0")
