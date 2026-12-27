"""Raw DEFLATE (RFC 1951) as the firmware uses it: wbits -15, no zlib header.

Two ways to produce a stream:
  * `compress` (zlib with a parameter search): from any content; reproduces the stock stream only when the
    stock compressor was zlib-compatible with those parameters.
  * `replay` (parse the stock stream into blocks and symbols, emit them again): reproduces a stock stream
    exactly without knowing its compressor. It describes one specific content; it is not a compressor.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field

from mstarfw.core.errors import FormatError

_LEN_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258]
_LEN_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0]
_DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
              4097, 6145, 8193, 12289, 16385, 24577]
_DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13]
_CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]
_MAX_OUT = 256 * 1024 * 1024


def inflate(data: bytes, limit: int = _MAX_OUT) -> tuple[bytes, int]:
    """(content, compressed bytes consumed). Raises FormatError if the stream is not complete."""
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(data, limit + 1)
    except zlib.error as e:
        raise FormatError(f"inflate failed: {e}") from e
    if len(out) > limit:
        raise FormatError("inflated size over the limit")
    if not d.eof:
        raise FormatError("DEFLATE stream is not complete")
    return out, len(data) - len(d.unused_data)


# ---- parsing into symbols -------------------------------------------------------------------------------


class _Bits:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def bit(self) -> int:
        i = self.pos
        if i >> 3 >= len(self.data):
            raise FormatError("DEFLATE stream ends inside a block")
        self.pos += 1
        return (self.data[i >> 3] >> (i & 7)) & 1

    def bits(self, n: int) -> int:
        v = 0
        for k in range(n):
            v |= self.bit() << k
        return v


def _canonical(lengths: list[int]) -> dict[tuple[int, int], int]:
    """(length, code) -> symbol."""
    count = [0] * 16
    for n in lengths:
        count[n] += 1
    count[0] = 0
    code, nxt = 0, [0] * 17
    for n in range(1, 16):
        code = (code + count[n - 1]) << 1
        nxt[n] = code
    table = {}
    for sym, n in enumerate(lengths):
        if n:
            table[(n, nxt[n])] = sym
            nxt[n] += 1
    return table


def _encoder(lengths: list[int]) -> dict[int, tuple[int, int]]:
    return {sym: (n, code) for (n, code), sym in _canonical(lengths).items()}


def _decode_sym(br: _Bits, table: dict[tuple[int, int], int]) -> int:
    code = n = 0
    while n < 15:
        code = (code << 1) | br.bit()
        n += 1
        if (n, code) in table:
            return table[(n, code)]
    raise FormatError("invalid Huffman code")


@dataclass
class Block:
    final: int
    btype: int
    header_bits: list[int]  # verbatim bits from BFINAL up to the first symbol (type 2), or empty
    lit_lengths: list[int] = field(default_factory=list)
    dist_lengths: list[int] = field(default_factory=list)
    symbols: list[tuple] = field(default_factory=list)  # ("L", byte) | ("M", lsym, lextra, dsym, dextra)
    stored: bytes = b""
    stored_pad: int = 0


@dataclass
class Parsed:
    blocks: list[Block]
    tail_pad: int  # the value of the bits after the last block up to the byte boundary
    size: int  # bytes consumed


_FIXED_LIT = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8


def parse(data: bytes) -> Parsed:
    br = _Bits(data)
    blocks = []
    while True:
        start = br.pos
        final, btype = br.bit(), br.bits(2)
        blk = Block(final, btype, [])
        if btype == 0:
            pad_len = -br.pos % 8
            blk.stored_pad = br.bits(pad_len)
            n, nn = br.bits(16), br.bits(16)
            if n ^ 0xFFFF != nn:
                raise FormatError("stored block length mismatch")
            at = br.pos >> 3
            blk.stored = data[at : at + n]
            if len(blk.stored) != n:
                raise FormatError("stored block is truncated")
            br.pos += 8 * n
        elif btype in (1, 2):
            if btype == 1:
                blk.lit_lengths, blk.dist_lengths = list(_FIXED_LIT), [5] * 30
            else:
                hlit, hdist, hclen = br.bits(5) + 257, br.bits(5) + 1, br.bits(4) + 4
                cl = [0] * 19
                for k in range(hclen):
                    cl[_CL_ORDER[k]] = br.bits(3)
                cl_table = _canonical(cl)
                lengths: list[int] = []
                while len(lengths) < hlit + hdist:
                    s = _decode_sym(br, cl_table)
                    if s < 16:
                        lengths.append(s)
                    elif s == 16:
                        if not lengths:
                            raise FormatError("repeat with no previous length")
                        lengths += [lengths[-1]] * (br.bits(2) + 3)
                    elif s == 17:
                        lengths += [0] * (br.bits(3) + 3)
                    else:
                        lengths += [0] * (br.bits(7) + 11)
                if len(lengths) != hlit + hdist:
                    raise FormatError("code length run overflows")
                blk.lit_lengths, blk.dist_lengths = lengths[:hlit], lengths[hlit:]
            blk.header_bits = [(data[i >> 3] >> (i & 7)) & 1 for i in range(start, br.pos)]
            lt, dt = _canonical(blk.lit_lengths), _canonical(blk.dist_lengths)
            while True:
                s = _decode_sym(br, lt)
                if s < 256:
                    blk.symbols.append(("L", s))
                elif s == 256:
                    break
                else:
                    if s > 285:
                        raise FormatError("bad length symbol")
                    le = br.bits(_LEN_EXTRA[s - 257])
                    d = _decode_sym(br, dt)
                    if d > 29:
                        raise FormatError("bad distance symbol")
                    de = br.bits(_DIST_EXTRA[d])
                    blk.symbols.append(("M", s, le, d, de))
        else:
            raise FormatError("invalid block type 3")
        blocks.append(blk)
        if final:
            break
    pad_len = -br.pos % 8
    tail_pad = br.bits(pad_len)
    return Parsed(blocks, tail_pad, br.pos >> 3)


def emit(parsed: Parsed) -> bytes:
    """The stream bytes from blocks and symbols (the exact inverse of `parse`)."""
    out: list[int] = []

    def put(value: int, n: int) -> None:
        out.extend((value >> k) & 1 for k in range(n))

    def put_code(n: int, code: int) -> None:
        out.extend((code >> (n - 1 - k)) & 1 for k in range(n))

    for blk in parsed.blocks:
        if blk.btype == 0:
            put(blk.final, 1)
            put(0, 2)
            put(blk.stored_pad, -len(out) % 8)
            put(len(blk.stored), 16)
            put(len(blk.stored) ^ 0xFFFF, 16)
            for b in blk.stored:
                put(b, 8)
            continue
        if blk.btype == 2:
            out.extend(blk.header_bits)
        else:
            put(blk.final, 1)
            put(1, 2)
        lit, dist = _encoder(blk.lit_lengths), _encoder(blk.dist_lengths)
        for s in blk.symbols:
            if s[0] == "L":
                put_code(*lit[s[1]])
            else:
                _, ls, le, ds, de = s
                put_code(*lit[ls])
                put(le, _LEN_EXTRA[ls - 257])
                put_code(*dist[ds])
                put(de, _DIST_EXTRA[ds])
        put_code(*lit[256])
    put(parsed.tail_pad, -len(out) % 8)
    return bytes(sum(out[i + k] << k for k in range(8)) for i in range(0, len(out), 8))


def replay(stream: bytes) -> bytes:
    """Re-emit a stream from its parsed symbols. Equal to `stream` for every stream this parser accepts."""
    return emit(parse(stream))


def expand(parsed: Parsed) -> bytes:
    """Content from symbols (used by tests to check the parser against zlib)."""
    out = bytearray()
    for blk in parsed.blocks:
        if blk.btype == 0:
            out += blk.stored
            continue
        for s in blk.symbols:
            if s[0] == "L":
                out.append(s[1])
            else:
                _, ls, le, ds, de = s
                length = _LEN_BASE[ls - 257] + le
                dist = _DIST_BASE[ds] + de
                for _ in range(length):
                    out.append(out[-dist])
    return bytes(out)


# ---- compression ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ZlibParams:
    level: int = 9
    mem_level: int = 8
    strategy: int = zlib.Z_DEFAULT_STRATEGY
    wbits: int = 15


def compress(data: bytes, params: ZlibParams = ZlibParams()) -> bytes:
    c = zlib.compressobj(params.level, zlib.DEFLATED, -params.wbits, params.mem_level, params.strategy)
    return c.compress(data) + c.flush()


SEARCH_QUICK = [ZlibParams(lvl, mem) for lvl in range(9, 0, -1) for mem in (8, 9)]
# For content over 1 MiB: levels 9, 6 and 1 only (each try costs seconds).
SEARCH_LARGE = [ZlibParams(9, 8), ZlibParams(6, 8), ZlibParams(1, 8)]
SEARCH_FULL = [
    ZlibParams(lvl, mem, st, wb)
    for lvl in range(9, -1, -1)
    for mem in range(1, 10)
    for st in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED)
    for wb in (15, 14, 13, 12, 11, 10, 9)
]


@dataclass
class SearchResult:
    exact: ZlibParams | None
    closest: ZlibParams
    closest_size: int
    original_size: int
    tried: int


def search(content: bytes, stream: bytes, candidates: list[ZlibParams] | None = None) -> SearchResult:
    """Find zlib parameters that reproduce `stream` from `content`, else the closest size."""
    best, best_delta, best_size, tried = None, None, 0, 0
    for p in candidates or SEARCH_QUICK:
        tried += 1
        s = compress(content, p)
        if s == stream:
            return SearchResult(p, p, len(s), len(stream), tried)
        delta = abs(len(s) - len(stream))
        if best_delta is None or delta < best_delta:
            best, best_delta, best_size = p, delta, len(s)
    assert best is not None
    return SearchResult(None, best, best_size, len(stream), tried)
