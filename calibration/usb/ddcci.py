"""The envelope of a DDC/CI message, the VESA standard for controlling a monitor.

    to the monitor     0x51, 0x80 + length, data..., checksum
    from the monitor   0x6E, 0x80 + length, data..., checksum
"""

import time

from .bridge import report_read, report_write

DDCCI_CHANNEL = 0x37  # 7-bit bus address; written as 0x6E, read as 0x6F

HOST_SRC_ADDR = 0x51
WRITE_SEED = 0x6E  # not sent, but part of the checksum; also the monitor's address at the start of a reply
READ_SEED = 0x50  # the same for a reply

RESPONSE_DELAY_S = 0.05  # the standard gives the monitor 40 to 50 ms for a reply


def checksum(seed: int, data) -> int:
    for b in data:
        seed ^= b
    return seed & 0xFF


def request(data: bytes) -> bytes:
    body = bytes([HOST_SRC_ADDR, 0x80 | len(data)]) + data
    return body + bytes([checksum(WRITE_SEED, body)])


def parse_reply(raw: bytes) -> bytes | None:
    """The data of a reply; b"" for the null message ("I do not know this"), None for a damaged one."""
    if len(raw) < 3 or raw[0] != WRITE_SEED or not raw[1] & 0x80:
        return None
    n = raw[1] & 0x7F
    if 3 + n > len(raw) or checksum(READ_SEED, raw[: 3 + n]):
        return None
    return bytes(raw[2 : 2 + n])


def exchange(dev, data: bytes, reply_bytes: int) -> bytes:
    """One message, and the raw reply. A reply left over from before is thrown away first."""
    while dev.read(65, timeout=15):
        pass
    report_write(dev, DDCCI_CHANNEL, request(data))
    time.sleep(RESPONSE_DELAY_S)
    return report_read(dev, DDCCI_CHANNEL, reply_bytes)
