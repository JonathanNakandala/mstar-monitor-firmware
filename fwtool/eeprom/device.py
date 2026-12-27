"""The only code that sends anything. Each kind of frame has its own method, checked against
regions.py; writing and factory mode are refused unless armed."""

import time

from .. import usb_bridge
from . import protocol, regions
from .config import Config
from .protocol import BadReply


class GateClosed(Exception):
    """The monitor answered with a null message: it is not in factory mode."""


class BankNotSelected(Exception):
    """The bank select could not be shown to work, so bank 1 addresses cannot be trusted."""


# Offsets in bank 1 whose low 16 bits are also allowlisted in bank 0, so a lost bank select can
# only ever read an allowed region. All are in cal_slot1.
BANK_PROBES = (0x1357E, 0x14000, 0x17000, 0x1A000)
BANK_PROBE_SIZE = 32


class Monitor:
    def __init__(self, dev, config: Config | None = None):
        self._hid = usb_bridge
        self.dev = dev
        self.config = config or Config()
        self.writes_armed = False
        self.factory_armed = False
        self._bank: int | None = None  # what was last sent; the firmware cannot be asked

    def open(self) -> None:
        report = bytearray(64)
        report[: len(protocol.SESSION_OPEN)] = protocol.SESSION_OPEN
        self.dev.write(bytes([0x00]) + bytes(report))
        time.sleep(self.config.reply_delay)

    def _send(self, payload: bytes, delay: float | None = None) -> None:
        while self.dev.read(65, timeout=15):
            pass
        self._hid.report_write(self.dev, protocol.DDC_CHANNEL, protocol.frame(payload))
        time.sleep(self.config.reply_delay if delay is None else delay)

    def _receive(self, body_length: int) -> bytes:
        raw = self._hid.report_read(self.dev, protocol.DDC_CHANNEL, body_length + 3)
        return protocol.parse_reply(raw)

    # -- reads ------------------------------------------------------------------------------

    def get_vcp(self, code: int) -> tuple[int, int, int]:
        """(result, maximum, current)."""
        if code not in protocol.VCP_CODES:
            raise ValueError(f"refusing Get VCP {code:#04x}")
        self._send(bytes([0x01, code]))
        body = self._receive(8)
        if len(body) != 8 or body[0] != 0x02 or body[2] != code:
            raise BadReply("unexpected reply body")
        return body[1], body[4] << 8 | body[5], body[6] << 8 | body[7]

    def dell_read(self, name: str) -> bytes:
        self._send(protocol.F1_READS[name])
        return self._receive(9)

    def select_bank(self, bank: int) -> None:
        self._send(protocol.BANK_FRAMES[bank])
        self._bank = bank

    def read_eeprom(self, offset: int, count: int) -> bytes:
        regions.check_read(offset, count)
        bank = offset >> 16
        request = protocol.read_payload(offset, count)
        for attempt in range(1, self.config.read_retries + 1):
            # Bank 1 is selected again every time: a power cycle would silently reset it.
            if bank or self._bank != bank:
                self.select_bank(bank)
            try:
                self._send(request)
                body = self._receive(count + 2)
                if not body:
                    raise GateClosed()
                if len(body) != count + 2 or body[:2] != b"\xc1\x09":
                    raise BadReply("unexpected reply body")
                data = body[2:]
                # A failed I2C read in the firmware leaves the request in the reply buffer.
                if count >= 3 and data[:3] == request[2:]:
                    raise BadReply(f"reply echoes the request at {offset:#x}")
                return data
            except (BadReply, TimeoutError):
                if attempt == self.config.read_retries:
                    raise
                time.sleep(self.config.reply_delay * 4)
        raise AssertionError("unreachable")

    def read_range(self, start: int, length: int, step: int = 32) -> bytes:
        return b"".join(self.read_eeprom(o, n) for o, n in regions.chunks(start, length, step))

    def verify_bank_select(self) -> None:
        """Show that selecting bank 1 changes what is read. Leaves bank 1 selected."""
        for high in BANK_PROBES:
            low = high - 0x10000
            self.select_bank(0)
            in_bank0 = self.read_eeprom(low, BANK_PROBE_SIZE)
            # read_eeprom selects bank 1 itself before the second read.
            if self.read_eeprom(high, BANK_PROBE_SIZE) != in_bank0:
                return
        raise BankNotSelected("banks 0 and 1 read the same at every probe offset")

    # -- writes -----------------------------------------------------------------------------

    def write_eeprom(self, offset: int, data: bytes) -> None:
        """One C0 02 frame. Never retried. The caller must read the bytes back."""
        if not self.writes_armed:
            raise PermissionError("writes are not armed")
        regions.check_write(offset, len(data))
        # Before every write: a lost select would put it in the other 64 KiB half.
        self.verify_bank_select()
        self.select_bank(offset >> 16)
        self._send(protocol.write_payload(offset, data), self.config.write_delay)
        self._bank = None  # so the read-back selects the bank again
        body = self._receive(len(protocol.WRITE_ACK))
        if not body:
            raise GateClosed()
        if body != protocol.WRITE_ACK:
            raise BadReply("unexpected reply to a write")

    def set_factory_mode(self, on: bool) -> bool:
        """C0 11. Returns the state the firmware reports afterwards."""
        if not self.factory_armed:
            raise PermissionError("factory mode changes are not armed")
        payload = protocol.FACTORY_ON if on else protocol.FACTORY_OFF
        self._send(payload, self.config.factory_delay)
        body = self._receive(3)
        if len(body) != 3 or body[:2] != b"\xc1\x11":
            raise BadReply("unexpected reply body")
        return body[2] != 0
