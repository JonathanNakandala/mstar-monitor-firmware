"""The pure-Python checksums (the oracle for the native core; see `checksums.py` for the switch).

Facts: the MST9U BDMA CRC engine computes CRC-32 with polynomial 0x04C11DB7, MSB first (not reflected),
seed 0, no final XOR; partitions end
with CRC-16 poly 0x8005, seed 0, MSB first, big endian. The Rust twin is emulator-rs/crates/mstar-checksums; the shared
golden vectors are mstar-py/vectors/checksums.tsv. `init` is the running state (0 starts), so `f(b, f(a)) == f(a + b)`.
"""

from __future__ import annotations

import zlib

_REV = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def _reverse32(value: int) -> int:
    return int.from_bytes(value.to_bytes(4, "little").translate(_REV), "big")


def crc32_boot(data: bytes, init: int = 0) -> int:
    """CRC-32 as the loader's DMA engine computes it (0x04C11DB7, seed `init`, not reflected)."""
    # the engine is MSB first; zlib is LSB first, so reflect bytes in and the 32-bit state in and out
    reflected = zlib.crc32(bytes(data).translate(_REV), _reverse32(init) ^ 0xFFFFFFFF) ^ 0xFFFFFFFF
    return _reverse32(reflected)


def _table16() -> list[int]:
    out = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x8005 if c & 0x8000 else c << 1) & 0xFFFF
        out.append(c)
    return out


_T16 = _table16()


def crc16_partition(data: bytes, init: int = 0) -> int:
    """CRC-16 (0x8005, seed `init`, not reflected), stored big endian at the end of a compressed partition."""
    c = init
    for b in data:
        c = ((c << 8) & 0xFFFF) ^ _T16[(c >> 8) ^ b]
    return c


def sum16(data: bytes, init: int = 0) -> int:
    """16-bit sum of every byte: what Dell's updater compares between file and chip read-back [C]."""
    return (init + sum(data)) & 0xFFFF
