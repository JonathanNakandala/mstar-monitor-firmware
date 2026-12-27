"""Number formats and messages of the Dell's calibration commands.

A message starts with F0 (change) or F1 (read), then a number that says what is meant. Read from the monitor's program
(handler at 0x2088be) and compared with Dell's own calibration program. `calibration/usb/ddcci.py` adds the envelope.
"""

from dataclasses import dataclass

import numpy as np

# Sub-codes this tool sends. Nothing else is ever built.
SUB_BRIGHTNESS, SUB_CONTRAST, SUB_MATRIX = 0x10, 0x12, 0x18
SUB_POST, SUB_GAMMA, SUB_PRE = 0x30, 0x31, 0x32
SUB_CHECKSUM, SUB_DATE, SUB_SAVE = 0x34, 0x40, 0x02

CHUNK = 32  # data bytes per table frame; the firmware takes up to 60, its FIFO is 64


@dataclass(frozen=True)
class Table:
    """One of the three 1D stages. `scale` is the value meaning 1.0; `limit` the largest the
    command field holds. Values between the two clip at full scale."""

    name: str
    sub: int
    entries: int  # per channel, on the wire
    scale: int
    record_offset: int
    record_flag: int
    limit: int

    @property
    def channel_bytes(self) -> int:
        return self.entries * 2


# 1.0 is what the firmware's own pass-through tables reach (run in the emulator), not the largest number the field holds.
# Taking the largest number as 1.0 overshoots by 0.4 % per stage. That fits what was seen on the monitor with an earlier
# version of this tool: codes 253 to 255 all read the same.
# De-gamma: the firmware uses every 4th entry, as 14 bits (register = value << 2).
PRE = Table("degamma", SUB_PRE, 1024, 0x3FC0, 0x000F, 2, 0x3FFF)
# Gamma: written as (value & 0x3fff) << 2 where the preset loader writes 14 bits raw, so the
# command takes 12 bits. The firmware's pass-through table is i*16, to 0x0FF0.
GAMMA = Table("gamma", SUB_GAMMA, 256, 0x0FF0, 0x180F, 3, 0x0FFF)
# Final LUT: written raw, 14 bits. The pass-through table is j*16: entry j stands for input j/1020.
POST = Table("final", SUB_POST, 1024, 0x3FC0, 0x1E0F, 1, 0x3FFF)
FINAL_ONE = 1020  # the final LUT entry that full-scale input reaches
TABLES = {t.name: t for t in (PRE, GAMMA, POST)}

MATRIX_OFFSET, MATRIX_FLAG = 0x3628, 9
BRIGHTNESS_OFFSET, BRIGHTNESS_FLAG = 0x363A, 10
CONTRAST_OFFSET, CONTRAST_FLAG = 0x363B, 11
RECORD_SIZE = 0x3640
MATRIX_ONE = 1024
MATRIX_LIMIT = 4095  # hardware registers are 13-bit two's complement


def to_codes(values, table: Table) -> np.ndarray:
    """(3, entries) floats in 0..1 to integer codes."""
    values = np.asarray(values, dtype=float)
    if values.shape != (3, table.entries):
        raise ValueError(f"{table.name}: expected (3, {table.entries}), got {values.shape}")
    if not np.all(np.isfinite(values)) or values.min() < -1e-9 or values.max() > 1 + 1e-9:
        raise ValueError(f"{table.name}: values outside 0..1")
    return np.rint(np.clip(values, 0, 1) * table.scale).astype(np.uint16)


def expand_degamma(values256) -> np.ndarray:
    """(3, 256) per input code to the 1024-entry wire table, so wire index 4k is exactly code k."""
    return np.repeat(np.asarray(values256, dtype=float), 4, axis=1)


def check_monotonic(codes: np.ndarray, name: str) -> None:
    if np.any(np.diff(codes.astype(int), axis=1) < 0):
        raise ValueError(f"{name}: table is not monotonic")


def chunks(table: Table):
    """(channel, offset, count) in the order the firmware needs: it loads the hardware when the
    chunk ending channel 2 arrives."""
    for channel in range(3):
        for offset in range(0, table.channel_bytes, CHUNK):
            yield channel, offset, min(CHUNK, table.channel_bytes - offset)


def table_write(table: Table, channel: int, offset: int, data: bytes) -> bytes:
    check_span(table, channel, offset, len(data))
    return bytes([0xF0, table.sub, channel, len(data), offset >> 8, offset & 0xFF]) + data


def table_read(table: Table, channel: int, offset: int, count: int) -> bytes:
    check_span(table, channel, offset, count)
    return bytes([0xF1, table.sub, channel, count, offset >> 8, offset & 0xFF])


def check_span(table: Table, channel: int, offset: int, count: int) -> None:
    if channel not in (0, 1, 2) or offset % 2 or count % 2 or not 2 <= count <= CHUNK:
        raise ValueError(f"bad chunk: channel {channel}, offset {offset}, count {count}")
    if not 0 <= offset <= table.channel_bytes - count:
        raise ValueError(f"chunk outside the {table.name} table: {offset}+{count}")


def words_be(codes) -> bytes:
    return np.asarray(codes, dtype=">u2").tobytes()


def xor(data: bytes) -> int:
    value = 0
    for byte in data:
        value ^= byte
    return value


def matrix_codes(matrix) -> list[int]:
    """3x3 floats (output = matrix @ input, row major) to Q10 integers."""
    matrix = np.asarray(matrix, dtype=float)
    if matrix.shape != (3, 3) or not np.all(np.isfinite(matrix)):
        raise ValueError("matrix must be a finite 3x3")
    codes = np.rint(matrix * MATRIX_ONE).astype(int).ravel()
    if codes.min() < -MATRIX_LIMIT or codes.max() > MATRIX_LIMIT:
        raise ValueError(f"matrix coefficient out of range: {matrix.tolist()}")
    return codes.tolist()


def matrix_write(matrix) -> bytes:
    # Negative values go as 14-bit two's complement, as Dell's program sends them.
    data = b"".join((c & 0x3FFF).to_bytes(2, "big") for c in matrix_codes(matrix))
    return bytes([0xF0, SUB_MATRIX]) + data


def decode_matrix(data: bytes) -> list[int]:
    """Read-back bytes to signed integers: the firmware sign-extends bit 12 before storing."""
    if len(data) != 18:
        raise ValueError("matrix reply must be 18 bytes")
    out = []
    for i in range(0, 18, 2):
        v = int.from_bytes(data[i : i + 2], "big")
        if v & 0x1000:
            v = (v & 0xFFF) - 0x1000
        out.append(v)
    return out


def level_write(sub: int, value: int) -> bytes:
    if sub not in (SUB_BRIGHTNESS, SUB_CONTRAST) or not 0 <= value <= 100:
        raise ValueError(f"bad level {sub:#x} {value}")
    return bytes([0xF0, sub, 0, value])


SAVE_FRAME = bytes([0xF0, SUB_SAVE])
