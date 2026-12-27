"""Reading the structures of a 16 MB flash image."""

import hashlib
import struct
import zlib
from dataclasses import dataclass

from mstarfw.core import containers as _shared

from . import layout


class ImageError(Exception):
    """The image does not have the expected structure."""


_DIGESTS: list[tuple[bytes, str]] = []  # most recent last: (the bytes object, its digest)
_DIGESTS_KEPT = 4
_DIGESTS_FROM = 1 << 16  # smaller inputs are cheaper to hash than to look up


def sha256(data: bytes) -> str:
    """Hex SHA-256. Large immutable `bytes` that were hashed a moment ago (the same object, or an equal
    one: length and a full comparison decide) return the stored digest, so a flash session that
    re-checks the same 16 MiB image does not hash it again. Anything mutable is always hashed."""
    if type(data) is not bytes or len(data) < _DIGESTS_FROM:
        return hashlib.sha256(data).hexdigest()
    for i, (known, digest) in enumerate(_DIGESTS):
        if known is data or (len(known) == len(data) and known == data):
            _DIGESTS.append(_DIGESTS.pop(i))
            return digest
    digest = hashlib.sha256(data).hexdigest()
    _DIGESTS.append((data, digest))
    del _DIGESTS[:-_DIGESTS_KEPT]
    return digest


def le32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _shared_core(group: str) -> bool:
    """The shared Rust reader is selected (MSTAR_IMAGE_CORE, default auto; `python` is the rollback)."""
    return _shared.active_cores()[group] == "rust"


def _descriptor_words(image: bytes, offset: int) -> tuple[int, ...]:
    """The eight descriptor words. The shared core answers when it can; on any failure (short input, odd types) the
    original `struct` call runs, so the exception and its text are exactly what they always were."""
    if _shared_core("descriptor") and type(image) is bytes:
        try:
            return _shared.descriptor_words(image, offset, 8)
        except Exception:  # noqa: BLE001
            pass
    return struct.unpack_from("<8I", image, offset)


@dataclass(frozen=True)
class Descriptor:
    prefix: int  # +0x00 flash offset of the prefix
    load: int  # +0x04 RAM address it is copied to
    load_end: int  # +0x08 load + image length
    end: int  # +0x0c flash end of the CRC range
    crc: int  # +0x14
    second: int  # +0x18 flash offset of a second descriptor, 0 in stock
    second_window: int  # +0x1c

    @classmethod
    def at(cls, image: bytes, offset: int) -> "Descriptor":
        w = _descriptor_words(image, offset)
        return cls(w[0], w[1], w[2], w[3], w[5], w[6], w[7])


@dataclass(frozen=True)
class Partition:
    id: int
    address: int
    length: int
    compressed: bool


def _entries(image: bytes, base: int, count: int):
    """(id, address, length, flags) for each table entry: the shared core when it can, else the original loop (which
    also raises `struct.error` for a table that runs off the image, and accepts an empty one)."""
    if _shared_core("table") and type(image) is bytes and count:
        try:
            return [tuple(e) for e in _shared.partition_entries(image, base)]
        except Exception:  # noqa: BLE001
            pass
    return [struct.unpack_from(">HIIB", image, base + 14 + 11 * i) for i in range(count)]


def partitions(image: bytes) -> dict[int, Partition]:
    base = layout.PARTITION_TABLE
    if image[base : base + 8] != bytes.fromhex("54454c0958336900"):
        raise ImageError("partition table magic not found")
    (count,) = struct.unpack_from(">H", image, base + 12)
    found = {}
    for pid, address, length, flags in _entries(image, base, count):
        found[pid] = Partition(pid, address, length, bool(flags & 4))
    return found


@dataclass(frozen=True)
class Stream:
    """A raw DEFLATE stream in flash: where it is, how long the stock stream is, its content."""

    start: int
    length: int
    data: bytes


def inflate(data: bytes) -> tuple[bytes, int]:
    """(content, compressed bytes consumed)."""
    decompressor = zlib.decompressobj(-15)
    try:
        out = decompressor.decompress(data)
    except zlib.error as e:
        raise ImageError(f"inflate failed: {e}") from e
    if not decompressor.eof:
        raise ImageError("inflate did not reach the end of the stream")
    return out, len(data) - len(decompressor.unused_data)


def app_stream(image: bytes) -> Stream:
    """The application. Its stored region is [start, image end - 6), then u32 size and u16."""
    desc = Descriptor.at(image, layout.DESCRIPTOR)
    start = desc.prefix + layout.PREFIX_LENGTH
    end = desc.prefix + le32(image, desc.prefix + layout.IMAGE_LENGTH_AT) - 6
    data, used = inflate(image[start:end])
    if len(data) != le32(image, end):
        raise ImageError("application size field does not match the inflated length")
    return Stream(start, used, data)


def partition_stream(image: bytes, part: Partition) -> Stream:
    if not part.compressed:
        raise ImageError(f"partition {part.id:04x} is not compressed")
    data, used = inflate(image[part.address : part.address + part.length])
    return Stream(part.address, used, data)
