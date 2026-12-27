"""DDC/CI frames and replies. Payloads are the bytes after `51 8n`. Standard library only.

Addresses in comments are index.tsv labels (file offset + 0x200000).
"""

DDC_CHANNEL = 0x37  # 7-bit I2C address of the monitor's DDC/CI engine
SESSION_OPEN = bytes([0x95, 0x00, 0x00])  # HID report that opens the I2C bridge at 100 kHz

# Dell set, page 2, code E1 (0x27dbec): selects which 64 KiB half C0 02 / C0 09 address. It sets
# RAM byte 0x46e0e5, sends nothing back and cannot be read.
BANK_FRAMES = {0: bytes([0xC8, 0x02, 0xE1, 0x00, 0x00]), 1: bytes([0xC8, 0x02, 0xE1, 0x00, 0x01])}

# C0 11 (0x27f0a9): factory mode. Saved in the EEPROM, so it survives a power cycle.
FACTORY_ON = bytes([0xC0, 0x11, 0x03])
FACTORY_OFF = bytes([0xC0, 0x11, 0x00])

# Body of the reply to a C0 02 write. The firmware sends it even if the I2C write failed.
WRITE_ACK = bytes([0xC1, 0x02, 0x00])

# Read-only Dell reads (0x2088be). F1 is not read-only in general: only these sub-codes are sent.
F1_READS = {
    "cal1_date": bytes([0xF1, 0x40, 0x01]),
    "cal2_date": bytes([0xF1, 0x40, 0x02]),
    "usage_time": bytes([0xF1, 0x75]),
    "uniformity": bytes([0xF1, 0x79]),
}

# Standard Get VCP codes saved by the values backup.
VCP_CODES = (0xE2, 0x14, 0xF0, 0xDC, 0x10, 0x12, 0x16, 0x18, 0x1A, 0x6C, 0x6E, 0x70, 0xEA,
             0xE0, 0xE4, 0x60, 0xC0, 0xC9)


class BadReply(Exception):
    """A reply that is malformed or not the one expected."""


def frame(payload: bytes) -> bytes:
    """DDC/CI request: 51, 0x80|len, payload, XOR checksum seeded with 0x6E."""
    body = bytes([0x51, 0x80 | len(payload)]) + payload
    checksum = 0x6E
    for byte in body:
        checksum ^= byte
    return body + bytes([checksum])


def parse_reply(raw: bytes) -> bytes:
    """Return the message body of a DDC/CI reply (empty for a null message)."""
    if len(raw) < 3 or raw[0] != 0x6E or not raw[1] & 0x80:
        raise BadReply("bad reply header")
    end = 2 + (raw[1] & 0x7F)
    checksum = 0x50
    for byte in raw[:end]:
        checksum ^= byte
    if end >= len(raw) or raw[end] != checksum:
        raise BadReply("bad reply length or checksum")
    return raw[2:end]


def read_payload(offset: int, count: int) -> bytes:
    """C0 09: count, then the low 16 offset bits, big endian."""
    return bytes([0xC0, 0x09, count, (offset >> 8) & 0xFF, offset & 0xFF])


def write_payload(offset: int, data: bytes) -> bytes:
    """C0 02: the layout of C0 09 followed by the data. This WRITES the EEPROM."""
    return bytes([0xC0, 0x02, len(data), (offset >> 8) & 0xFF, offset & 0xFF]) + data
