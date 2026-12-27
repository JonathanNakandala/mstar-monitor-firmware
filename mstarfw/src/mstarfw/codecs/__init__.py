"""Registry of named encodings. Each codec has decode, encode and roundtrip_report."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from mstarfw.core.errors import MstarfwError
from mstarfw.codecs import deflate, gzip133, resources


@dataclass
class Decoded:
    value: Any
    params: dict = field(default_factory=dict)  # JSON-able; what encode needs to rebuild the same bytes


@dataclass
class RoundtripReport:
    codec: str
    exact: bool  # encode(decode(x)) == x
    original_size: int
    encoded_size: int
    method: str  # how the bytes were produced
    detail: dict = field(default_factory=dict)


@dataclass
class Codec:
    name: str
    description: str
    decode: Callable[[bytes], Decoded]
    encode: Callable[[Any, dict], bytes]

    def roundtrip_report(self, data: bytes) -> RoundtripReport:
        dec = self.decode(data)
        out = self.encode(dec.value, dec.params)
        return RoundtripReport(self.name, out == data, len(data), len(out), dec.params.get("method", "serialise"), dict(dec.params))


# ---- deflate -------------------------------------------------------------------------------------------


def _deflate_decode(stream: bytes) -> Decoded:
    content, used = deflate.inflate(stream)
    if used != len(stream):
        raise MstarfwError("trailing bytes after the DEFLATE stream")
    res = deflate.search(content, stream, None if len(content) < (1 << 20) else deflate.SEARCH_LARGE)
    if res.exact:
        params = {"method": "zlib", "level": res.exact.level, "mem_level": res.exact.mem_level, "strategy": res.exact.strategy,
                  "wbits": res.exact.wbits, "exact": True}
    else:
        c = res.closest
        params = {"method": "zlib", "level": c.level, "mem_level": c.mem_level, "strategy": c.strategy, "wbits": c.wbits,
                  "exact": False, "closest_size": res.closest_size, "original_size": res.original_size,
                  "size_delta": res.closest_size - res.original_size}
    return Decoded(content, params)


def _deflate_encode(content: bytes, params: dict) -> bytes:
    p = deflate.ZlibParams(params.get("level", 9), params.get("mem_level", 8), params.get("strategy", 0), params.get("wbits", 15))
    return deflate.compress(content, p)


# ---- gzip 1.3.3 (the stock compressor) -------------------------------------------------------------------


def _gzip133_decode(stream: bytes) -> Decoded:
    content, used = deflate.inflate(stream)
    if used != len(stream):
        raise MstarfwError("trailing bytes after the DEFLATE stream")
    return Decoded(content, {"method": "gzip133", "level": 9})


def _gzip133_encode(content: bytes, params: dict) -> bytes:
    return gzip133.compress(content, params.get("level", 9))


# ---- resource containers -------------------------------------------------------------------------------


def _wrap(cls):
    return (lambda data: Decoded(cls.parse(data)), lambda value, params: value.serialise())


REGISTRY: dict[str, Codec] = {}


def register(codec: Codec) -> None:
    REGISTRY[codec.name] = codec


register(Codec("deflate", "raw DEFLATE (wbits -15), zlib parameter search", _deflate_decode, _deflate_encode))
register(Codec("gzip133", "raw DEFLATE as gzip 1.3.3 level 9 writes it (MStar mscompress, the stock compressor)",
               _gzip133_decode, _gzip133_encode))
for _name, _cls, _doc in (
    ("mst-bitmaps", resources.BitmapContainer, "MST bitmap container (partitions 0810, 0880)"),
    ("mst-strings", resources.StringContainer, "MST UTF-16LE string container (partition 0820)"),
    ("tnof-font", resources.Font, "tNoF bitmap font (partitions 0110 to 0122)"),
):
    _d, _e = _wrap(_cls)
    register(Codec(_name, _doc, _d, _e))


def get(name: str) -> Codec:
    try:
        return REGISTRY[name]
    except KeyError:
        raise MstarfwError(f"unknown codec {name!r}; known: {', '.join(sorted(REGISTRY))}") from None
