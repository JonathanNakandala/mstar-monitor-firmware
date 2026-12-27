"""Two readers for the HDR tests: the firmware's own rounding of a luminance to a code, and the first HDR table it programs."""

import struct

APP_BASE = 0x203800
CODES = 0x4006B6  # 16-bit PQ codes: 5 nit steps below 100, 50 below 1000, 500 below 10000
RECORDS, RECORD_BYTES = 0x80CA5000, 4944 * 32  # the download records the firmware leaves in memory, 32 bytes each
FULL = 0xFFF00000


def nits_to_pq_code(app: bytes, nits: int) -> int:
    """What the stock routine at 0x2b6c1b gives: a mastering luminance as a 10-bit PQ code."""

    def u16(ram: int) -> int:
        return struct.unpack_from("<H", app, ram - APP_BASE)[0]

    if nits == 0:
        return 0
    if nits < 10:
        return u16(CODES + ((nits * 2 + 0x46) & 0xFF) * 2)
    if nits >= 10000:
        return 0x3FF
    step, low, base = (5, 10, 0x24) if nits < 100 else (50, 100, 0x36) if nits < 1000 else (500, 1000, 0x48)
    n, part = divmod(nits - low, step)
    a, b = (u16(CODES + (base + 0x36 + n + k) * 2) for k in (0, 1))
    return (part * b + (step - part) * a) // step


def lut0(records: bytes) -> list[int]:
    """The 512 entries of the first table (signal to light). Each is a small float in its record: 14 bits, then a 5-bit shift."""
    out = []
    for i in range(512):
        record = int.from_bytes(records[32 * i:32 * (i + 1)], "little")
        if record >> 116 & 0x3FF != i:
            raise ValueError(f"record {i} does not carry its own index")
        word = record >> 28 & 0x7FFFF
        out.append(word >> 5 << (word & 31))
    return out
