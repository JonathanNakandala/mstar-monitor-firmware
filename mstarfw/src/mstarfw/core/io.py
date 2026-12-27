"""Byte sources and bounds-checked readers. No printing, no logging configuration."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from mstarfw.core.errors import BoundsError


def sha256(data: bytes | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def load(source: bytes | bytearray | memoryview | str | Path) -> bytes:
    """Bytes from a path or from a bytes-like object."""
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    return Path(source).read_bytes()


class Reader:
    """Sequential and random access over bytes; every access is bounds checked."""

    def __init__(self, data: bytes, pos: int = 0):
        self.data = data
        self.pos = pos

    def __len__(self) -> int:
        return len(self.data)

    def _check(self, offset: int, size: int) -> None:
        if offset < 0 or size < 0 or offset + size > len(self.data):
            raise BoundsError(f"read of {size} bytes at {offset:#x} leaves the {len(self.data):#x}-byte buffer")

    def slice(self, offset: int, size: int) -> bytes:
        self._check(offset, size)
        return self.data[offset : offset + size]

    def unpack(self, fmt: str, offset: int | None = None):
        at = self.pos if offset is None else offset
        size = struct.calcsize(fmt)
        self._check(at, size)
        values = struct.unpack_from(fmt, self.data, at)
        if offset is None:
            self.pos += size
        return values

    def u8(self, offset: int | None = None) -> int:
        return self.unpack("<B", offset)[0]

    def u16le(self, offset: int | None = None) -> int:
        return self.unpack("<H", offset)[0]

    def u16be(self, offset: int | None = None) -> int:
        return self.unpack(">H", offset)[0]

    def u32le(self, offset: int | None = None) -> int:
        return self.unpack("<I", offset)[0]

    def u32be(self, offset: int | None = None) -> int:
        return self.unpack(">I", offset)[0]
