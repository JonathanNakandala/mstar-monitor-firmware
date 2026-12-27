"""One channel of the monitor's final colour table in the packed form its firmware reads: 256 values of 14 bits in 320 bytes."""

import numpy as np

TOP14 = 0x3FFF
ENTRIES = 256
PACKED = 320


def pack_channel(values) -> bytes:
    """256 14-bit values to Dell's 320 bytes, choosing the nearest representable value.

    Entry 0 is absolute (multiple of 16). Entries 1..247 are free in bits 5:0 and step bits 13:6
    by 0..15. Entries 248..255 have no bit 0. A 257th value fills the last byte.
    """
    values = np.asarray(values)
    if values.shape != (ENTRIES,) or values.min() < 0 or values.max() > TOP14:
        raise ValueError("a channel needs 256 values within 0..16383")
    if np.any(np.diff(values.astype(int)) < 0):
        raise ValueError("table is not monotonic")
    out = bytearray(PACKED)
    first = min(int(values[0] + 8) // 16, 1023)
    out[1] = first >> 2
    out[0] = first & 3
    prev = first << 4

    def follow(wanted: int, step: int) -> int:
        low_top = 64 - step
        best = None
        for high in range(prev >> 6, min((prev >> 6) + 15, 255) + 1):
            low = min(max(wanted - high * 64, 0), low_top)
            low = min(int(low + step // 2) // step * step, low_top)
            value = high * 64 + low
            if value >= prev and (best is None or abs(value - wanted) < abs(best - wanted)):
                best = value
        if best is None:  # no value in this block is high enough at this resolution
            raise ValueError("table cannot be packed without going backwards")
        return best

    for i in range(1, ENTRIES):
        step = 1 if i < 248 else 2
        value = follow(int(values[i]), step)
        high, low = (value >> 6) - (prev >> 6), value & 63
        if i < 248:
            group, k = divmod(i, 4)
            out[5 * group] |= (low & 3) << (2 * k)
            out[5 * group + 1 + k] = high << 4 | low >> 2
        else:
            k = i - 248
            out[0x136] |= ((low >> 1) & 1) << k
            out[0x137 + k] = high << 4 | low >> 2
        prev = value
    value = follow(int(values[-1]), 4)
    out[0x13F] = ((value >> 6) - (prev >> 6)) << 4 | (value & 63) >> 2
    return bytes(out)


def unpack_channel(data: bytes) -> np.ndarray:
    """What the monitor makes of the packed bytes (the first 256 values)."""
    if len(data) != PACKED:
        raise ValueError("a packed channel is 320 bytes")
    out: list[int] = []
    for i in range(ENTRIES):
        if i == 0:
            out.append((data[1] << 2 | data[0] & 3) << 4)
            continue
        if i < 248:
            group, k = divmod(i, 4)
            byte = data[5 * group + 1 + k]
            extra = (data[5 * group] >> (2 * k)) & 3
        else:
            byte = data[0x137 + i - 248]
            extra = ((data[0x136] >> (i - 248)) & 1) << 1
        out.append((((out[-1] >> 6) + (byte >> 4)) << 6) + ((byte & 15) << 2) + extra)
    return np.array(out, dtype=np.int64)
