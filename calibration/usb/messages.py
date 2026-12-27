"""Messages of the custom menu's live build: opcode 0xB5, a command, its arguments. Every message gets a reply.

The monitor answers only while it is armed, which is done by hand in its menu: Custom > Live calibration, hold SELECT.
No message can arm it. What it takes goes to its working memory and is gone after a power cycle.
"""

from .ddcci import exchange, parse_reply

OPCODE, CHUNK = 0xB5, 24  # CHUNK: data bytes in one message
REPLY_BYTES = 19
STATES = ["disarmed", "armed", "receiving", "loaded"]
ERRORS = [
    "ok",
    "wrong state",
    "bad message",
    "bad length",
    "wrong version or hook",
    "out of order",
    "CRC mismatch",
    "unknown command",
]


class Stop(Exception):
    """Something is not as it must be. The message is for the person at the keyboard."""


def payload(command: int, args: bytes = b"") -> bytes:
    return bytes([OPCODE, command]) + args


class HidTransport:
    """The monitor's USB bridge."""

    def __init__(self):
        from .bridge import open_channel, open_device

        self.dev = open_device()
        open_channel(self.dev)

    def exchange(self, message: bytes) -> bytes:
        return exchange(self.dev, message, REPLY_BYTES)

    def close(self):
        self.dev.close()


def ask(transport, message: bytes, tries: int = 3) -> bytes:
    """One message and its reply; repeated for a lost or damaged one (the monitor accepts a repeated data message)."""
    for _ in range(tries):
        try:
            data = parse_reply(transport.exchange(message))
        except (TimeoutError, OSError, ValueError):
            data = None
        if data == b"":
            raise Stop("the monitor does not know these messages: not armed (hold SELECT on Custom > Live calibration), "
                       "or it does not run the live build of the custom menu")
        if data and data[0] == OPCODE and len(data) in (12, 16):
            return data
    raise Stop("no valid reply")
