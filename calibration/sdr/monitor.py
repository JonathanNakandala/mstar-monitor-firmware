"""The only code here that talks to the monitor. Every message is checked against a list of allowed ones, whose effect was
followed in the monitor's program. What changes something must also have been armed first.

Sent:
  Get VCP 10 12 E2 F0 EA C9              reads
  F1 10 12 18 30 31 32 34 40             reads: these, and only these, really are reads
  Set VCP F0 = 5 or 6                    selects CAL1 or CAL2 (only with `select_by_message`)
  F0 10 12 18 30 31 32                   the slot's working copy and the picture, gone at power-off
  F0 02                                  SAVES the working copy into the settings memory

Never sent, although some look like reads. The monitor does not look at F0 or F1 for all of them:
  F1 02                                  saves, exactly like F0 02
  F1 73                                  stores the stages' switches and the uniformity grid
  F1 14                                  clears the working copy
  F1 35 36 37                            load pass-through tables
  F0 79 without a value                  switches uniformity on: the checksum is taken as the value
  F0 70, F0 40                           write the settings memory at once
  C0, C8                                 factory mode and direct access to memory
  any other Set VCP
"""

import time

import numpy as np
from usb.ddcci import DDCCI_CHANNEL, parse_reply, request

from . import encode as enc

VCP_CODES = (0x10, 0x12, 0xE2, 0xF0, 0xEA, 0xC9)
SLOT_PRESET = {1: 5, 2: 6}  # value of VCP F0 when CAL1 / CAL2 is selected
REPLY_DELAY_S = 0.05
APPLY_DELAY_S = 0.5  # after the piece that loads a table
SELECT_DELAY_S = 3.0  # the preset and the slot's stored record; not measured
SAVE_DELAY_S = 5.0  # the record is 13,888 bytes; how long the monitor takes is not measured


class Refused(Exception):
    """The tool will not do this."""


class BadReply(Exception):
    """A reply that is damaged, or not the one expected."""


class HidTransport:
    """The real monitor, over its USB hub. Opening it asks the monitor for its model first (fwtool/model.py)."""

    def __init__(self):
        from usb import bridge

        self._bridge = bridge
        self.dev = bridge.open_device()
        try:
            bridge.open_channel(self.dev)
        except BaseException:
            self.dev.close()
            raise

    def send(self, data: bytes) -> None:
        while self.dev.read(65, timeout=15):  # a reply left over from before
            pass
        self._bridge.report_write(self.dev, DDCCI_CHANNEL, data)

    def receive(self, length: int) -> bytes:
        return self._bridge.report_read(self.dev, DDCCI_CHANNEL, length)

    def close(self) -> None:
        self.dev.close()


def is_read_payload(payload: bytes) -> bool:
    if len(payload) == 2 and payload[0] == 0x01:
        return payload[1] in VCP_CODES
    if len(payload) < 2 or payload[0] != 0xF1:
        return False
    sub = payload[1]
    if sub in (enc.SUB_BRIGHTNESS, enc.SUB_CONTRAST, enc.SUB_MATRIX, enc.SUB_CHECKSUM):
        return len(payload) == 2
    if sub == enc.SUB_DATE:
        return len(payload) == 3 and payload[2] in (1, 2)
    for table in enc.TABLES.values():
        if sub == table.sub and len(payload) == 6:
            return payload == enc.table_read(table, payload[2], payload[4] << 8 | payload[5], payload[3])
    return False


def select_payload(slot: int) -> bytes:
    """Set VCP F0 to CAL1 or CAL2, as Dell's program sends it. The only Set VCP that is ever built."""
    return bytes([0x03, 0xF0, 0x00, SLOT_PRESET[slot]])


def is_write_payload(payload: bytes) -> bool:
    if len(payload) < 2 or payload[0] != 0xF0:
        return False
    sub = payload[1]
    if sub == enc.SUB_SAVE:
        return len(payload) == 2
    if sub == enc.SUB_MATRIX:
        return len(payload) == 20
    if sub in (enc.SUB_BRIGHTNESS, enc.SUB_CONTRAST):
        return len(payload) == 4 and payload[2] == 0 and payload[3] <= 100
    for table in enc.TABLES.values():
        if sub == table.sub and len(payload) > 6 and payload[3] == len(payload) - 6:
            enc.check_span(table, payload[2], payload[4] << 8 | payload[5], payload[3])
            return True
    return False


class Monitor:
    def __init__(self, transport, delay: float = 1.0, retries: int = 40, select_by_message: bool = False):
        """`delay` scales every wait; 0 for the simulated monitor."""
        self.transport = transport
        self.delay = delay
        self.retries = retries
        self.writable = False
        self.saving_allowed = False
        self.save_sent = False
        self.select_by_message = select_by_message  # otherwise the person selects the slot in the menu

    def _sleep(self, seconds: float) -> None:
        if self.delay:
            time.sleep(seconds * self.delay)

    def _exchange(self, payload: bytes, body_length: int) -> bytes:
        """The reply, once two agree: a reply with a repeated byte can have a right checksum by chance. At the bridge's
        fast speed about half of the long replies had one; at the slow speed used here 400 replies were clean."""
        if not is_read_payload(payload):
            raise Refused(f"not an allowed read: {payload.hex(' ')}")
        error = None
        seen = set()
        for _ in range(self.retries):
            self.transport.send(request(payload))
            self._sleep(REPLY_DELAY_S)
            try:
                body = parse_reply(self.transport.receive(body_length + 3))
                if body is None or len(body) != body_length:
                    raise BadReply(f"expected {body_length} bytes, got {'a damaged reply' if body is None else len(body)}")
                if body in seen:
                    return body
                seen.add(body)
                error = BadReply("no two replies agreed")
            except (BadReply, TimeoutError) as e:
                error = e
                self._sleep(0.02)
        raise BadReply(f"no good reply to {payload.hex(' ')}: {error}")

    def _write(self, payload: bytes) -> None:
        if not self.writable:
            raise Refused("writes are not armed")
        if payload == enc.SAVE_FRAME and not self.saving_allowed:
            raise Refused("saving to the settings memory is not armed")
        if not is_write_payload(payload):
            raise Refused(f"not an allowed write: {payload.hex(' ')}")
        self.transport.send(request(payload))
        self._sleep(REPLY_DELAY_S)

    # reads

    def vcp(self, code: int) -> int:
        body = self._exchange(bytes([0x01, code]), 8)
        if body[0] != 0x02 or body[1] != 0 or body[2] != code:
            raise BadReply(f"VCP {code:#04x} not answered: {body.hex(' ')}")
        return body[6] << 8 | body[7]

    def preset_slot(self) -> int | None:
        value = self.vcp(0xF0) & 0xFF
        return next((slot for slot, v in SLOT_PRESET.items() if v == value), None)

    def require_slot(self, slot: int) -> None:
        if self.preset_slot() != slot:
            raise Refused(f"select Color Space > CAL{slot} in the monitor's menu first")
        self._require_sdr()

    def _require_sdr(self) -> None:
        if self.vcp(0xEA) & 1:
            raise Refused("turn Smart HDR off first")

    def select_slot(self, slot: int) -> None:
        """Select CAL1 or CAL2 and read the choice back. Selecting the other slot makes the monitor load it from the settings
        memory. The monitor stays on that preset and remembers it, as after a choice in the menu."""
        if not self.select_by_message:
            raise Refused("selecting by message is off")
        self._require_sdr()
        self.transport.send(request(select_payload(slot)))
        self._sleep(SELECT_DELAY_S)
        self.require_slot(slot)

    def date_record(self, slot: int) -> bytes:
        return self._exchange(bytes([0xF1, enc.SUB_DATE, slot]), 9)

    def read_table(self, table: enc.Table, step: int = enc.CHUNK) -> np.ndarray:
        data = bytearray()
        for channel in range(3):
            for offset in range(0, table.channel_bytes, step):
                count = min(step, table.channel_bytes - offset)
                data += self._exchange(enc.table_read(table, channel, offset, count), count)
        return np.frombuffer(bytes(data), dtype=">u2").astype(np.uint16).reshape(3, table.entries)

    def read_matrix(self) -> list[int]:
        return enc.decode_matrix(self._exchange(bytes([0xF1, enc.SUB_MATRIX]), 18))

    def read_level(self, sub: int) -> int:
        return self._exchange(bytes([0xF1, sub]), 2)[1]

    # writes to the working copy and the picture

    def write_table(self, table: enc.Table, codes: np.ndarray) -> None:
        codes = np.asarray(codes)
        if codes.shape != (3, table.entries) or codes.max() > table.limit or codes.min() < 0:
            raise Refused(f"{table.name}: wrong shape or range")
        enc.check_monotonic(codes, table.name)
        for channel, offset, count in enc.chunks(table):
            data = enc.words_be(codes[channel, offset // 2 : (offset + count) // 2])
            payload = enc.table_write(table, channel, offset, data)
            for attempt in range(self.retries):
                self._write(payload)
                if channel == 2 and offset + count == table.channel_bytes:
                    self._sleep(APPLY_DELAY_S)
                # The monitor reports the XOR of the last piece it stored.
                low, _high = self._exchange(bytes([0xF1, enc.SUB_CHECKSUM]), 2)
                if low == enc.xor(data):
                    break
                if attempt == self.retries - 1:
                    raise BadReply(f"{table.name}: checksum mismatch at {channel}:{offset}")

    def write_matrix(self, matrix) -> None:
        self._write(enc.matrix_write(matrix))
        self._sleep(APPLY_DELAY_S)

    def write_level(self, sub: int, value: int) -> None:
        self._write(enc.level_write(sub, value))
        self._sleep(APPLY_DELAY_S)

    def save(self) -> None:
        """The whole working copy goes into the slot of the CAL preset that is selected NOW."""
        self.save_sent = self.writable and self.saving_allowed  # also when the cable fails while it is being sent
        self._write(enc.SAVE_FRAME)
        self._sleep(SAVE_DELAY_S)
