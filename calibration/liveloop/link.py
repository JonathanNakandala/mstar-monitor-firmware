"""The computer's side of the live channel: status, sending only what changed, and going back to stock. The monitor's side is
`firmware/livecal/live_proto.c`; the framing is in `calibration/usb`."""

import struct
import time
from dataclasses import dataclass

import format2
from usb import messages as ctl

STATUS, BEGIN, DATA, COMMIT, DROP, TO_STOCK, STAGES, GET = range(8)
DEFAULTS, ACTIVE = 0, 1
SOURCES = ("none", "stored, copy A", "stored, copy B", "live")
MODES = ("stock", "calibrated", "reference", "zoned", "pleasing")
CHUNK = ctl.CHUNK
STATUS_AGAIN = 3
Stop = ctl.Stop
# Test switches (firmware/livecal/stages.c): those of the data in force come back after every load of stock's HDR tables,
# those set by hand (`Link.switch`) last until the next load.
SWITCHES = format2.SWITCHES
NEUTRAL, REPLACED, UNIFORM, DIMMING_SET = 16, 32, 64, 128


@dataclass(frozen=True)
class Status:
    error: int
    state: str
    version: int
    mode: str
    hdr: bool
    shown: bool  # the mode has an HDR picture
    applied: bool  # stock's last load of its tables wrote the data in force
    source: str
    start_mode: str
    loads: int  # of stock's tables since the data changed; 255: that many or more
    received: int
    crc: int
    commits: int
    look: int
    strength: int  # of the "strength" switch, on stock's saturation slider; 50: no change
    switches: int  # sum of SWITCHES
    neutral: bool  # six-colour saturation and hue are as after a power-on
    replaced: bool  # ... because values another preset left were set aside
    uniform: bool  # every zone of the backlight is asked full now
    dimming_set: bool  # the Dimming row is not on Auto

    @classmethod
    def parse(cls, data: bytes) -> "Status":
        _, error, state, picture, source, loads, received, crc, commits, look, stages = struct.unpack(
            ">6BHIHBB", data)
        if state >> 4 != format2.VERSION:
            raise Stop(f"the monitor speaks data format {state >> 4}, not {format2.VERSION}: another build")
        return cls(error, ctl.STATES[state & 3], state >> 4, MODES[(picture & 7) % 5], bool(picture & 8),
                   bool(picture & 16), bool(picture & 32), SOURCES[source & 3],
                   MODES[(source >> 4) % 5], loads, received, crc, commits, look & 3, look >> 2, stages & 15,
                   bool(stages & NEUTRAL), bool(stages & REPLACED), bool(stages & UNIFORM), bool(stages & DIMMING_SET))


def changes(old: bytes, new: bytes) -> list[tuple[int, bytes]]:
    """The pieces by which `new` differs from `old`. The CRC field goes with the commit."""
    out, at = [], format2.CRC_FROM
    while at < len(new):
        if old[at] != new[at]:
            piece = new[at : at + CHUNK]
            while piece[-1] == old[at + len(piece) - 1]:
                piece = piece[:-1]
            out.append((at, piece))
            at += len(piece)
        else:
            at += 1
    return out


@dataclass(frozen=True)
class Switches:
    data: dict[str, tuple[tuple[str, ...], int]]  # by entry: (names, strength or 0), of the data in force
    now: tuple[str, ...]  # on the registers
    strength: int
    manual: bool  # set by a message, until stock's next load

    def text(self) -> str:
        def show(names, strength):
            return ", ".join(f"{n} {strength}" if n == "strength" else n for n in names) or "none"

        rows = [f"  {name:18} {show(*held)}" for name, held in self.data.items()]
        by = "by hand" if self.manual else "from the data"
        return "\n".join(["switches in the data", *rows, f"  {'on now':18} {show(self.now, self.strength)} ({by})"])


class Link:
    """`current` is the block the monitor holds as far as this side knows; None after a doubt."""

    def __init__(self, transport, sleep=time.sleep):
        self.transport, self.sleep = transport, sleep
        self.current: bytes | None = None
        self.messages = 0

    def ask(self, command: int, args: bytes = b"") -> Status:
        self.messages += 1
        return Status.parse(ctl.ask(self.transport, ctl.payload(command, args)))

    def order(self, command: int, args: bytes = b"") -> Status:
        status = self.ask(command, args)
        if status.error:
            raise Stop(f"command {command} refused: {ctl.ERRORS[status.error % len(ctl.ERRORS)]}")
        return status

    def status(self) -> Status:
        """Asks again after a lost reply: the question changes nothing. No other message is repeated here."""
        for left in range(STATUS_AGAIN, -1, -1):
            try:
                return self.ask(STATUS)
            except Stop as e:
                if not left or "no valid reply" not in str(e):
                    raise
                self.sleep(1.0)

    def plan(self, block: bytes) -> tuple[int, list[tuple[int, bytes]]]:
        """(base, pieces): on top of the data in force if that is known, else on the defaults."""
        if self.current is not None:
            return ACTIVE, changes(self.current, block)
        return DEFAULTS, changes(format2.block({}), block)

    def send(self, block: bytes) -> int:
        """Makes `block` the data in force; the number of messages. Until the commit nothing changes."""
        crc = struct.pack(">I", format2.crc_of(format2.check(block)))
        base, pieces = self.plan(block)
        before = self.messages
        if base == ACTIVE and self.status().crc != format2.crc_of(self.current):
            base, pieces = DEFAULTS, changes(format2.block({}), block)  # someone dropped it
        self.order(BEGIN, bytes([base]) + crc)
        for at, piece in pieces:
            self.order(DATA, struct.pack(">H", at) + piece)
        self.order(COMMIT, crc)
        self.current = block
        return self.messages - before

    def confirm(self, tries: int = 20, pause: float = 0.5) -> Status | None:
        """The status once stock has loaded its tables with the data in force, or None."""
        for _ in range(tries):
            status = self.status()
            if status.crc == format2.crc_of(self.current) and status.applied and status.loads:
                return status
            self.sleep(pause)
        return None

    def switch(self, which: int, strength: int = 40) -> Status:
        """Sets the test switches to exactly `which`. Needs one of our modes on an HDR picture."""
        return self.order(STAGES, bytes([which, strength]))

    def switches(self) -> "Switches":
        """What the data in force holds and what is on the registers. Needs build C3."""
        self.messages += 1
        data = ctl.ask(self.transport, ctl.payload(GET, b"\x02"))
        if len(data) != 16 or data[0] != ctl.OPCODE or data[2] != 0xE2 or data[1]:
            raise Stop(f"no answer with switches (a build before C3 has none): {data.hex(' ')}")
        names = lambda bits: tuple(n for n, bit in SWITCHES.items() if bits & bit)  # noqa: E731
        held = {name: (names(data[3 + 2 * i]), data[4 + 2 * i]) for i, name in enumerate(format2.ENTRIES)}
        return Switches(held, names(data[9]), data[10], bool(data[11]))

    def drop(self) -> Status:
        self.current = None
        return self.order(DROP)
