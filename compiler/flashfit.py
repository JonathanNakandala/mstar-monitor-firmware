#!/usr/bin/env python3
"""flashfit: compress a patched Dell UP2718Q program so that only a few 4 KB blocks of flash differ from stock.

    poetry run python -I compiler/flashfit.py PATCHED_APP.bin [--out .mstarfw/flashfit/NAME] [--verify]

The stock DEFLATE stream is kept bit for bit except inside a few windows. A window starts and ends at the edge of a token or block and
is replaced by exactly the same number of bits: end the current block, one new block with its own tables, then a copy of the old
block's header, so that the later stock tokens decode as before. Spare bits are used up by writing some matches as literals. Every
match in the stream that would now copy a wrong byte is inside a window.

It works on files only. It reads the dump up to 0x15e474, the end of the program, without the places in `HOLES`. The block at 0x15e000 is
shared with another partition and is never changed. `--verify` makes a scratch image in `.mstarfw/` (the start of the dump, then zeros),
sets the checksum word of that image only, boots it in the emulator, compares what the firmware unpacked with PATCHED_APP, and empties
the image and the machine state again. The output is a raw DEFLATE stream, not a flash image.

The work is done in Rust (`emulator-rs/crates/mstar-flashfit`) when `mstar_native` is built, else by the Python code below; both give the
same bytes. `MSTAR_FLASHFIT_CORE=python|rust|auto` (default `auto`) chooses.
"""
from __future__ import annotations

import argparse
import bisect
import functools
import heapq
import json
import os
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DUMP = ROOT / "firmware-library/UP2718Q-full-1.bin"
DUMP_SIZE = 0x1000000
# Places in the dump that are never read: part of the small processor's code (both copies) and a signed partition.
BANKS = (0x10080, 0x20080)
HOLES = (*((bank + 0x2520, bank + 0x2650) for bank in BANKS), (0x15E478, 0x17E480))
WORK = ROOT / ".mstarfw/flashfit"
EMU = ROOT / ".mstarfw/patchkit/bin/emu"
SECTOR = 0x1000
STREAM_AT, TAIL_AT, HEAD_END = 0x33880, 0x15E46E, 0x15E474
FROZEN_SECTOR = 0x15E000           # shared with another partition: never changed
CRC_WORD_AT, RANGE_START = 0x10014, 0x30080
APP_RAM, APP_ENTRY = 0x203800, 0x29DD5B
MAX_DIST, MAX_SYMBOLS = 32505, 32000

ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)
LBASE = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258)
LEXTRA = (0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0)
DBASE = (1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193,
         12289, 16385, 24577)
DEXTRA = (0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13)
LSYM = [0] * 259
for _i in range(29):
    for _n in range(LBASE[_i], min(259, LBASE[_i] + (1 << LEXTRA[_i]))):
        LSYM[_n] = _i
LSYM[258] = 28
ENDS = [b - 1 for b in LBASE[9:]]      # the longest length of each length code from 12 up


def dsym(d: int) -> int:
    return bisect.bisect_right(DBASE, d) - 1


class NoFit(Exception):
    pass


try:  # optional Rust core (mstar-py/README.md); only `MSTAR_FLASHFIT_CORE=rust` raises without it
    from mstar_native import _core as _native

    _NATIVE = getattr(_native, "FlashFit", None)
    _NATIVE_ERROR = None if _NATIVE else "mstar_native is too old for the flashfit core: rebuild it"
except ImportError as exc:  # pragma: no cover - depends on the environment
    _NATIVE, _NATIVE_ERROR = None, f"{type(exc).__name__}: {exc}"


def active_core() -> str:
    """Which core a new `Fitter` uses: "python" or "rust" (from `MSTAR_FLASHFIT_CORE`, read on every call)."""
    mode = (os.environ.get("MSTAR_FLASHFIT_CORE") or "auto").strip().lower()
    if mode not in ("python", "rust", "auto"):
        raise ValueError(f"MSTAR_FLASHFIT_CORE must be one of python|rust|auto, got {mode!r}")
    if mode == "python" or (mode == "auto" and _NATIVE is None):
        return "python"
    if _NATIVE is None:
        raise ImportError(f"MSTAR_FLASHFIT_CORE=rust, but the core is not importable ({_NATIVE_ERROR}); "
                          "build it with: poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return "rust"


# -- Huffman ------------------------------------------------------------------------------------------------------------------------
def codes(lengths: list[int]) -> list[int]:
    """Canonical codes, bit-reversed so that they can be appended to an LSB-first bit buffer."""
    out, code = [0] * len(lengths), 0
    for size in range(1, 16):
        code <<= 1
        for s, n in enumerate(lengths):
            if n == size:
                out[s] = int(format(code, f"0{size}b")[::-1], 2)
                code += 1
    return out


def limited_lengths(freq: list[int], limit: int) -> list[int]:
    """Length-limited Huffman code lengths (package-merge); at least two symbols get a code."""
    used = [s for s, f in enumerate(freq) if f]
    for s in range(len(freq)):
        if len(used) >= 2:
            break
        if s not in used:
            used.append(s)
    items = sorted((max(1, freq[s]), (s,)) for s in used)
    packs: list = []
    for level in range(limit):
        merged = list(heapq.merge(items, packs))
        if level < limit - 1:
            packs = [(a[0] + b[0], a[1] + b[1]) for a, b in zip(merged[::2], merged[1::2])]
    out = [0] * len(freq)
    for _, syms in merged[: 2 * len(used) - 2]:
        for s in syms:
            out[s] += 1
    return out


class Writer:
    def __init__(self) -> None:
        self.parts: list[tuple[int, int]] = []
        self.n = 0

    def put(self, value: int, bits: int) -> None:
        self.parts.append((value, bits))
        self.n += bits

    def value(self) -> int:
        def join(parts):
            if len(parts) == 1:
                return parts[0]
            m = len(parts) // 2
            a, b = join(parts[:m]), join(parts[m:])
            return a[0] | b[0] << a[1], a[1] + b[1]

        return join(self.parts)[0] if self.parts else 0


# -- stock stream -------------------------------------------------------------------------------------------------------------------
class Stream:
    """Blocks and tokens of a raw DEFLATE stream with their bit positions (stored blocks are not supported)."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.blocks: list[dict] = []
        self.tbit: list[int] = []
        self.tout: list[int] = []
        self.tlen: list[int] = []
        self.tdist: list[int] = []      # 0 = literal, tlen then 1
        self.tlit: list[int] = []
        pos, out, final = 0, 0, 0
        padded = data + bytes(8)

        def peek(n: int) -> int:
            return (int.from_bytes(padded[pos >> 3:(pos >> 3) + 8], "little") >> (pos & 7)) & ((1 << n) - 1)

        def take(n: int) -> int:
            nonlocal pos
            v = peek(n)
            pos += n
            return v

        def table(lengths):
            top = max(lengths)
            t = [None] * (1 << top)
            for s, (c, n) in enumerate(zip(codes(lengths), lengths)):
                if n:
                    for k in range(c, 1 << top, 1 << n):
                        t[k] = (s, n)
            return t, top

        while not final:
            start = pos
            final, kind = take(1), take(2)
            if kind == 2:
                nlit, ndist, ncode = take(5) + 257, take(5) + 1, take(4) + 4
                meta = [0] * 19
                for i in range(ncode):
                    meta[ORDER[i]] = take(3)
                mt, mtop = table(meta)
                lengths: list[int] = []
                while len(lengths) < nlit + ndist:
                    s, n = mt[peek(mtop)]
                    pos += n
                    if s < 16:
                        lengths.append(s)
                    elif s == 16:
                        lengths += [lengths[-1]] * (3 + take(2))
                    else:
                        lengths += [0] * (3 + take(3) if s == 17 else 11 + take(7))
                lit, dist = lengths[:nlit], lengths[nlit:]
            elif kind == 1:
                lit, dist = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8, [5] * 30
            else:
                raise NoFit("stored block in the stock stream")
            lt, ltop = table(lit)
            dt, dtop = table(dist) if any(dist) else ([None], 0)
            blk = {"bit": start, "body": pos, "out": out, "first": len(self.tbit), "lit": (lit + [0] * 286)[:288],
                   "dist": (dist + [0] * 30)[:30], "final": bool(final)}
            while True:
                at = pos
                s, n = lt[peek(ltop)]
                pos += n
                if s == 256:
                    break
                self.tbit.append(at)
                self.tout.append(out)
                if s < 256:
                    self.tlen.append(1)
                    self.tdist.append(0)
                    self.tlit.append(s)
                    out += 1
                    continue
                length = LBASE[s - 257] + take(LEXTRA[s - 257])
                d, n = dt[peek(dtop)]
                pos += n
                dist_ = DBASE[d] + take(DEXTRA[d])
                self.tlen.append(length)
                self.tdist.append(dist_)
                self.tlit.append(0)
                out += length
            blk.update(eob=at, end=pos, out_end=out, stop=len(self.tbit))
            self.blocks.append(blk)
        self.bits, self.size = pos, out

    def token_end(self, i: int) -> int:
        j = i + 1
        if j < len(self.tbit):
            b = bisect.bisect_right([x["first"] for x in self.blocks], i) - 1
            return self.tbit[j] if j < self.blocks[b]["stop"] else self.blocks[b]["eob"]
        return self.blocks[-1]["eob"]

    def boundaries(self) -> list[tuple[int, int, int, bool]]:
        """(bit, output offset, block, mid-block) where a window may start or end, in stream order."""
        out = []
        for k, b in enumerate(self.blocks):
            out.append((b["bit"], b["out"], k, False))
            out += [(self.tbit[i], self.tout[i], k, True) for i in range(b["first"] + 1, b["stop"])]
            out.append((b["eob"], b["out_end"], k, True))
        out.append((self.bits, self.size, len(self.blocks) - 1, False))
        return out


# -- encoder ------------------------------------------------------------------------------------------------------------------------
def common(buf: bytes, a: int, b: int, limit: int) -> int:
    n = 0
    while n + 16 <= limit and buf[a + n:a + n + 16] == buf[b + n:b + n + 16]:
        n += 16
    while n < limit and buf[a + n] == buf[b + n]:
        n += 1
    return n


def matches(buf: bytes, lo: int, hi: int, depth: int = 512) -> list[list[tuple[int, int]]]:
    """For each position of [lo, hi): [(length, shortest distance)] with increasing length."""
    chains: dict[bytes, list[int]] = {}
    for p in range(max(0, lo - MAX_DIST), lo):
        chains.setdefault(buf[p:p + 3], []).append(p)
    out = []
    for p in range(lo, hi):
        found: list[tuple[int, int]] = []
        limit, best = min(258, hi - p), 2
        chain = chains.setdefault(buf[p:p + 3], [])
        if limit >= 3:
            for k in range(len(chain) - 1, max(-1, len(chain) - 1 - depth), -1):
                q = chain[k]
                if p - q > MAX_DIST:
                    break
                if buf[q + best] != buf[p + best]:
                    continue
                n = common(buf, p, q, limit)
                if n > best:
                    best = n
                    found.append((n, p - q))
                    if n == limit:
                        break
        chain.append(p)
        out.append(found)
    return out


def parse(buf: bytes, lo: int, hi: int, cand: list, lit_cost: list, dist_cost: list) -> list[tuple[int, int]]:
    """Cheapest tokens [(length, distance)] (distance 0 = literal) for buf[lo:hi] under the given symbol costs."""
    n = hi - lo
    len_cost = [0] * 259
    for length in range(3, 259):
        len_cost[length] = lit_cost[257 + LSYM[length]] + LEXTRA[LSYM[length]]
    cost = [0] * (n + 1)
    pick: list = [None] * n
    for i in range(n - 1, -1, -1):
        best, choice = lit_cost[buf[lo + i]] + cost[i + 1], (1, 0)
        low = 3
        for top, d in cand[i]:
            s = dsym(d)
            dc = dist_cost[s] + DEXTRA[s]
            # every length up to 16, then the last length of each code and the longest; inside a long run only the longest
            lengths = (top,) if top == 258 else (*range(low, min(top, 16) + 1), *ENDS[bisect.bisect_left(ENDS, max(low, 17)):bisect.bisect_left(ENDS, top)], top)
            for length in lengths:
                if length >= low:
                    c = len_cost[length] + dc + cost[i + length]
                    if c < best:
                        best, choice = c, (length, d)
            low = top + 1
        cost[i], pick[i] = best, choice
    out, i = [], 0
    while i < n:
        out.append(pick[i])
        i += pick[i][0]
    return out


def tables(buf: bytes, lo: int, toks: list) -> tuple[list[int], list[int]]:
    lf, df = [0] * 286, [0] * 30
    p = lo
    for length, d in toks:
        if d:
            lf[257 + LSYM[length]] += 1
            df[dsym(d)] += 1
        else:
            lf[buf[p]] += 1
        p += length
    lf[256] += 1
    for v in set(buf[lo:p]):      # every byte of the window keeps a literal code, so matches can be written out as literals
        lf[v] = lf[v] or 1
    return limited_lengths(lf, 15), limited_lengths(df, 15)


def header(lit: list[int], dist: list[int], final: bool) -> tuple[int, int]:
    nlit = max(257, max(i for i, n in enumerate(lit) if n) + 1)
    ndist = max(1, max(i for i, n in enumerate(dist) if n) + 1)
    seq, rle, i = lit[:nlit] + dist[:ndist], [], 0
    while i < len(seq):
        v, j = seq[i], i
        while j < len(seq) and seq[j] == v:
            j += 1
        run = j - i
        if v == 0 and run >= 3:
            run = min(run, 138)
            rle.append((18, run - 11, 7) if run >= 11 else (17, run - 3, 3))
        elif v and run >= 4:
            rle.append((v, 0, 0))
            run = min(run - 1, 6)
            rle.append((16, run - 3, 2))
            run += 1
        else:
            rle.append((v, 0, 0))
            run = 1
        i += run
    freq = [0] * 19
    for s, *_ in rle:
        freq[s] += 1
    meta = limited_lengths(freq, 7)
    ncode = max(4, max(k for k, s in enumerate(ORDER) if meta[s]) + 1)
    mc, w = codes(meta), Writer()
    w.put(int(final) | 2 << 1, 3)
    w.put(nlit - 257, 5)
    w.put(ndist - 1, 5)
    w.put(ncode - 4, 4)
    for k in range(ncode):
        w.put(meta[ORDER[k]], 3)
    for s, extra, bits in rle:
        w.put(mc[s], meta[s])
        w.put(extra, bits)
    return w.value(), w.n


def split(buf: bytes, lo: int, toks: list, chunk: int = 1024) -> list[list]:
    """The tokens cut into blocks: chunks of `chunk` tokens, then the pair that saves most is merged while any pair saves."""
    parts = [toks[k:k + chunk] for k in range(0, len(toks), chunk)]
    starts, p = [], lo
    for part in parts:
        starts.append(p)
        p += sum(t[0] for t in part)

    def size(at: int, part: list) -> int:
        lit, dist = tables(buf, at, part)
        return encode_block(buf, (at, part, lit, dist), False).n

    sizes = [size(a, t) for a, t in zip(starts, parts)]

    def gain(k: int) -> tuple:
        if len(parts[k]) + len(parts[k + 1]) > MAX_SYMBOLS:
            return -1, 0
        n = size(starts[k], parts[k] + parts[k + 1])
        return sizes[k] + sizes[k + 1] - n, n

    gains = [gain(k) for k in range(len(parts) - 1)]
    while gains:
        k = max(range(len(gains)), key=lambda x: gains[x][0])
        if gains[k][0] < 0:
            break
        parts[k:k + 2] = [parts[k] + parts[k + 1]]
        sizes[k:k + 2] = [gains[k][1]]
        del starts[k + 1], gains[k]
        for x in (k - 1, k):
            if 0 <= x < len(gains):
                gains[x] = gain(x)
    return parts


def optimal(buf: bytes, lo: int, hi: int, iterations: int = 3) -> list[tuple[int, list, list, list]]:
    """Blocks [(start, tokens, lit lengths, dist lengths)] for buf[lo:hi]."""
    cand = matches(buf, lo, hi, 128)
    toks = parse(buf, lo, hi, cand, [8] * 256 + [7] * 30, [5] * 30)
    lit, dist = tables(buf, lo, toks)
    toks = parse(buf, lo, hi, cand, [n or 13 for n in lit], [n or 13 for n in dist])
    out, p = [], lo
    for part in split(buf, lo, toks):
        end = p + sum(t[0] for t in part)
        best = None
        for _ in range(iterations):
            lit, dist = tables(buf, p, part)
            block = (p, part, lit, dist)
            n = encode_block(buf, block, False).n
            if best is None or n < best[0]:
                best = n, block
            sub = [[(top, d) for top, d in ((min(t, end - p - i), d) for t, d in cand[p - lo + i]) if top >= 3] for i in range(end - p)]
            part = parse(buf, p, end, sub, [x or 13 for x in lit], [x or 13 for x in dist])
        out.append(best[1])
        p = end
    return out


def encode_block(buf: bytes, block: tuple, final: bool, bare: bool = False) -> Writer:
    """Header, tokens and end-of-block code; `bare`: the tokens only, inside a stock block with these tables."""
    p, toks, lit, dist = block
    lc, dc = codes(lit), codes(dist)
    w = Writer()
    if not bare:
        w.put(*header(lit, dist, final))
    for length, d in toks:
        if d:
            s, t = LSYM[length], dsym(d)
            w.put(lc[257 + s], lit[257 + s])
            w.put(length - LBASE[s], LEXTRA[s])
            w.put(dc[t], dist[t])
            w.put(d - DBASE[t], DEXTRA[t])
        else:
            w.put(lc[buf[p]], lit[buf[p]])
        p += length
    if not bare:
        w.put(lc[256], lit[256])
    return w


def stretch(buf: bytes, blocks: list, slack: int) -> list:
    """The same blocks made exactly `slack` bits longer by writing matches (partly) as literals."""
    if not slack:
        return blocks
    options = []                    # (block, token, extra bits, replacement tokens)
    for bi, (p, toks, lit, dist) in enumerate(blocks):
        for ti, (length, d) in enumerate(toks):
            if d:
                s, t = LSYM[length], dsym(d)
                old = lit[257 + s] + LEXTRA[s] + dist[t] + DEXTRA[t]
                seen = []
                bytes_ = buf[p:p + length]
                alts = [(0, length)] + [(n, length - n) for n in range(3, min(length, 40))]
                for keep, nlit in alts:
                    if not all(lit[v] for v in bytes_[keep:]):
                        continue
                    new = sum(lit[v] for v in bytes_[keep:])
                    if keep:
                        k = LSYM[keep]
                        if not lit[257 + k]:
                            continue
                        new += lit[257 + k] + LEXTRA[k] + dist[t] + DEXTRA[t]
                    extra = new - old
                    if extra > 0 and extra not in seen:
                        seen.append(extra)
                        options.append((bi, ti, extra, ([(keep, d)] if keep else []) + [(1, 0)] * nlit))
            p += length
    by_token: dict = {}
    for bi, ti, extra, repl in options:
        by_token.setdefault((bi, ti), []).append((extra, repl))
    chosen: dict = {}
    for key, alts in by_token.items():     # coarse part: whole matches, until about 3000 bits are left
        if slack <= 3000:
            break
        extra, repl = max((a for a in alts if a[0] <= slack - 1500), default=(0, None), key=lambda a: a[0])
        if extra:
            chosen[key] = repl
            slack -= extra
    mask, reach, history = (1 << (slack + 1)) - 1, 1, []
    for key, alts in by_token.items():     # exact part: at most one option per remaining match
        if key in chosen:
            continue
        history.append((key, alts, reach))
        new = reach
        for extra, _ in alts:
            new |= reach << extra
        reach = new & mask
        if reach >> slack & 1:
            break
    if not reach >> slack & 1:
        raise NoFit(f"cannot use up exactly {slack} spare bits")
    left = slack
    for key, alts, before in reversed(history):
        if before >> left & 1:
            continue
        for extra, repl in alts:
            if extra <= left and before >> (left - extra) & 1:
                chosen[key] = repl
                left -= extra
                break
    out = []
    for bi, (p, toks, lit, dist) in enumerate(blocks):
        new_toks = []
        for ti, t in enumerate(toks):
            new_toks += chosen.get((bi, ti), [t])
        out.append((p, new_toks, lit, dist))
    return out


# -- windows ------------------------------------------------------------------------------------------------------------------------
def kept_literals(toks: list) -> list[int]:
    out, p = [], 0
    for length, d in toks:
        if not d:
            out.append(p)
        p += length
    return out


class Fitter:
    def __init__(self, stream: bytes, new_app: bytes, base: int = STREAM_AT, limit: int = FROZEN_SECTOR) -> None:
        d = zlib.decompressobj(-15)
        self.old_app = d.decompress(stream)
        if not d.eof or len(self.old_app) != len(new_app):
            raise NoFit("the patched application must have the stock size")
        self.raw, self.app, self.base, self.limit = stream, new_app, base, limit
        self.core = None
        if active_core() == "rust":
            try:
                self.core = _NATIVE(stream, self.old_app, new_app, base, limit)
            except ValueError as e:
                raise NoFit(str(e)) from None
        else:
            self.s, self.bounds  # parse now, as the constructor always has

    # the Python core's view of the stock stream, built on first use
    @functools.cached_property
    def s(self) -> Stream:
        return Stream(self.raw)

    @functools.cached_property
    def value(self) -> int:
        return int.from_bytes(self.raw, "little")

    @functools.cached_property
    def bounds(self) -> list:
        return self.s.boundaries()

    @functools.cached_property
    def bound_bits(self) -> list[int]:
        return [b[0] for b in self.bounds]

    def dirty(self) -> list[tuple[int, int]]:
        """Bit ranges of the stock tokens that would no longer give the intended bytes."""
        s, new, old = self.s, self.app, self.old_app
        step = 4096
        diff = [i for k in range(0, len(new), step) if new[k:k + step] != old[k:k + step]
                for i in range(k, min(len(new), k + step)) if new[i] != old[i]]
        if not diff:
            return []
        first = bisect.bisect_right(s.tout, diff[0]) - 1
        last = bisect.bisect_right(s.tout, diff[-1] + 32768)
        out = []
        for i in range(first, last):
            p, n, d = s.tout[i], s.tlen[i], s.tdist[i]
            if not d:
                ok = new[p] == s.tlit[i]
            else:
                src = new[p - d:p - d + n] if d >= n else (new[p - d:p] * (n // d + 1))[:n]
                ok = new[p:p + n] == src
            if not ok:
                out.append((s.tbit[i], s.token_end(i)))
        return out

    def sector(self, bit: int) -> int:
        return (self.base + (bit >> 3)) // SECTOR

    def window(self, first: int, last: int) -> tuple[int, int, int]:
        """(A, B, new bits) for the sectors first..last; raises NoFit."""
        lo = (first * SECTOR - self.base) * 8
        hi = min(((last + 1) * SECTOR - self.base) * 8, (self.limit - self.base) * 8)
        i = bisect.bisect_left(self.bound_bits, lo)
        j = bisect.bisect_right(self.bound_bits, hi) - 1
        if i >= j:
            raise NoFit("empty window")
        return i, j, 0

    def encode(self, i: int, j: int) -> tuple[int, int, int, int]:
        """The replacement for boundaries i..j: (A, B, bits value, spare bits before stretching)."""
        (a, pa, ka, mid_a), (b, pb, kb, mid_b) = self.bounds[i], self.bounds[j]
        if ka == kb and mid_a and mid_b and pb - pa < 200000:  # inside one stock block: try its own tables first (no new header)
            blk = self.s.blocks[ka]
            absent = 10**9
            toks = parse(self.app, pa, pb, matches(self.app, pa, pb, 256), [n or absent for n in blk["lit"]],
                         [n or absent for n in blk["dist"]])
            block = (pa, toks, blk["lit"], blk["dist"])
            if all(blk["lit"][self.app[pa + k]] for k in kept_literals(toks)):
                spare = (b - a) - encode_block(self.app, block, False, True).n
                if spare >= 0:
                    try:
                        w = encode_block(self.app, stretch(self.app, [block], spare)[0], False, True)
                        assert w.n == b - a, (w.n, b - a)
                        return a, b, w.value(), spare
                    except NoFit:
                        pass
        head, tail = Writer(), Writer()
        if mid_a:
            lit = self.s.blocks[ka]["lit"]
            head.put(codes(lit)[256], lit[256])
        if mid_b:
            blk = self.s.blocks[kb]
            tail.put(self.value >> blk["bit"] & ((1 << (blk["body"] - blk["bit"])) - 1), blk["body"] - blk["bit"])
        final = b == self.s.bits
        blocks = optimal(self.app, pa, pb)

        def emit(bl):
            return [encode_block(self.app, x, final and k == len(bl) - 1) for k, x in enumerate(bl)]

        spare = (b - a) - head.n - tail.n - sum(w.n for w in emit(blocks))
        if spare < 0:
            e = NoFit(f"{-spare} bits too long")
            e.deficit = -spare
            raise e
        blocks = stretch(self.app, blocks, spare)
        w = Writer()
        for part in [head, *emit(blocks), tail]:
            w.put(part.value(), part.n)
        assert w.n == b - a, (w.n, b - a)
        return a, b, w.value(), spare

    def attempt(self, g0: int, g1: int, f: int, last: int, dirty: list) -> tuple:
        i, j, _ = self.window(f, last)
        need = [r for r in dirty if f <= self.sector(r[0]) and self.sector(r[1] - 1) <= last]
        if any(r[0] < self.bounds[i][0] or r[1] > self.bounds[j][0] for r in need) or any(
                g0 <= self.sector(r[0]) <= g1 and r not in need for r in dirty):
            raise NoFit("a token that must change crosses the window edge")
        return f, last, self.encode(i, j)

    def search(self, g0: int, g1: int, dirty: list, max_grow: int, say) -> tuple | None:
        """The smallest window found around the sectors g0..g1: step by the size of the deficit, then bisect."""
        lowest, highest = self.sector(0), (self.limit - 1) // SECTOR
        grow, failed, found, size = 0, -1, None, None
        while True:
            lefts = sorted(range(grow + 1), key=lambda v: abs(2 * v - grow)) if grow <= 3 else [grow // 2, grow, 0]
            deficit = 0
            for left in lefts:
                f, last = max(lowest, g0 - left), min(highest, g1 + grow - left)
                try:
                    found, size = self.attempt(g0, g1, f, last, dirty), grow
                    break
                except NoFit as e:
                    say(f"sectors {f:#x}..{last:#x}: {e}")
                    d = getattr(e, "deficit", 0)
                    deficit = min(deficit or d, d or deficit)
            if size == grow:
                if grow - failed <= 1:
                    return found
                grow = (grow + failed) // 2
                continue
            failed = grow
            if size is not None:
                if size - failed <= 1:
                    return found
                grow = (size + failed) // 2
            elif grow >= max_grow:
                return None
            else:
                grow = min(max_grow, grow + max(1, deficit // 1800))

    def _fit_python(self, max_grow: int, say) -> tuple[bytes, list, list, int, list]:
        """(new stream, changed sectors, sectors that must change, tokens that must change, [(first, last, bits, spare)])."""
        dirty = self.dirty()
        frozen = [r for r in dirty if r[1] > (self.limit - self.base) * 8]
        if frozen:
            raise NoFit("a token that must change lies in the frozen last sector")
        must = sorted({x for a, b in dirty for x in range(self.sector(a), self.sector(b - 1) + 1)})
        groups: list[list[int]] = []
        for x in must:
            if groups and x <= groups[-1][1] + 1:
                groups[-1][1] = x
            else:
                groups.append([x, x])
        done: list = []             # (first sector, last sector, encoded)
        while groups:
            g0, g1 = groups.pop(0)
            found = self.search(g0, g1, dirty, max_grow, say)
            if not found:
                raise NoFit(f'no window of up to {max_grow} extra sectors around {g0:#x}..{g1:#x}')
            f, last, _ = found
            clash = [w for w in done if not (w[1] < f or w[0] > last)] + [g for g in groups if g[0] <= last]
            if clash:               # windows that share a sector are redone as one
                done = [w for w in done if w not in clash]
                groups = [g for g in groups if g not in clash]
                groups.insert(0, [min(g0, f, *(c[0] for c in clash)), max(g1, last, *(c[1] for c in clash))])
                continue
            say(f"sectors {f:#x}..{last:#x}: fits, {found[2][3]} spare bits")
            done.append(found)
        value = self.value
        for _, _, (a, b, bits, _) in done:
            mask = (1 << (b - a)) - 1
            value = value & ~(mask << a) | bits << a
        new = value.to_bytes(len(self.raw), "little")
        changed = sorted({(self.base + i) // SECTOR for i in range(len(new)) if new[i] != self.raw[i]})
        return new, changed, must, len(dirty), [(f, last, e[1] - e[0], e[3]) for f, last, e in done]

    def fit(self, max_grow: int = 200, say=None) -> tuple[bytes, dict]:
        if self.core is None:
            new, changed, must, tokens, done = self._fit_python(max_grow, say or (lambda *_: None))
        else:
            result, message = self.core.fit(max_grow, say)
            if result is None:
                raise NoFit(message)
            new, changed, must, tokens, done = result
        d = zlib.decompressobj(-15)
        if d.decompress(new) != self.app or not d.eof:
            raise NoFit("internal error: the new stream does not inflate to the patched application")
        crc = [CRC_WORD_AT // SECTOR] if changed else []
        return new, {
            "stream_bytes": len(new),
            "sectors_stream": [hex(x * SECTOR) for x in changed],
            "sectors_total": len(changed) + len(crc),
            "crc_word_sector": hex(CRC_WORD_AT // SECTOR * SECTOR),
            "lower_bound_total": len(must) + len(crc),
            "sectors_holding_tokens_that_must_change": [hex(x * SECTOR) for x in must],
            "tokens_that_must_change": tokens,
            "windows": [{"sectors": [hex(f * SECTOR), hex(last * SECTOR)], "bits": bits, "spare_bits": spare} for f, last, bits, spare in done],
        }


# -- stock head and emulator check ------------------------------------------------------------------------------------------------
def read_dump(path: Path = DUMP, size: int = DUMP_SIZE) -> bytes:
    """The first `size` bytes of the dump without its `HOLES`, which stay 0xFF. One small routine at the edge of a hole is needed to boot:
    it is filled in from its twin just behind the hole."""
    image = bytearray(b"\xff" * size)
    view, at = memoryview(image), 0
    with open(path, "rb", buffering=0) as f:  # unbuffered: a buffer would read ahead into the holes
        for start, end in (*HOLES, (size, size)):
            f.seek(at)
            while at < min(start, size):
                got = f.readinto(view[at:min(start, size)])
                if not got:
                    raise ValueError(f"{path}: shorter than {size} bytes")
                at += got
            at = min(end, size)
    for bank in BANKS:
        image[bank + 0x2649:bank + 0x2650] = image[bank + 0x265B:bank + 0x2662]
    return bytes(image)


def stock_head() -> bytes:
    return read_dump(size=HEAD_END)


def stock_stream() -> bytes:
    return stock_head()[STREAM_AT:TAIL_AT]


def scratch_image(stream: bytes, path: Path, set_crc: bool = True) -> dict:
    """Dump head with `stream`, zeros after 0x15e474; the checksum word is set in this scratch image only."""
    from mstarfw.core.checksums import crc32_boot

    if ROOT / ".mstarfw" not in path.resolve().parents:
        raise NoFit("scratch images go below .mstarfw/ only")
    head = bytearray(stock_head())
    head[STREAM_AT:TAIL_AT] = stream
    crc = crc32_boot(bytes(head[RANGE_START:HEAD_END]))
    if set_crc:
        head[CRC_WORD_AT:CRC_WORD_AT + 4] = crc.to_bytes(4, "little")
    path.write_bytes(bytes(head) + bytes(0x1000000 - len(head)))
    return {"boot_crc_word": f"{crc:#010x}"}


def app_from_snapshot(snap: bytes, size: int) -> bytes:
    """The application area of DRAM from an `emu snapshot` file: its pages are records (index, 4096, bytes)."""
    pages, at, mark = {}, 0, (4096).to_bytes(4, "little")
    while (at := snap.find(mark, at)) >= 0:
        n = at - 4
        if snap[n + 4104 + 4:n + 4104 + 8] == mark:        # a run of page records
            while snap[n + 4:n + 8] == mark:
                pages[int.from_bytes(snap[n:n + 4], "little")] = snap[n + 8:n + 4104]
                n += 4104
            break
        at += 1
    first, last = APP_RAM // 4096, (APP_RAM + size - 1) // 4096
    missing = [k for k in range(first, last + 1) if k not in pages]
    if missing:
        raise NoFit(f"snapshot lacks {len(missing)} application pages")
    data = b"".join(pages[k] for k in range(first, last + 1))
    return data[APP_RAM % 4096:APP_RAM % 4096 + size]


def verify(stream: bytes, app: bytes, out: Path) -> dict:
    """Boot the scratch image through the emulated loader and compare what its inflater wrote with `app`."""
    image, snap = out / "scratch_image.bin", out / "snapshot.bin"
    try:
        info = scratch_image(stream, image)
        r = subprocess.run([str(EMU), "snapshot", str(image), "--board", "dell-up2718q", "--until-pc", hex(APP_ENTRY), "--out", str(snap)],
                           capture_output=True, text=True, timeout=900, cwd=ROOT)
        if r.returncode:
            raise NoFit(f"the emulated boot failed: {(r.stderr or r.stdout).strip()[-600:]}")
        got = app_from_snapshot(snap.read_bytes(), len(app))
    finally:                        # no bootable bytes and no machine state are left behind
        for path in (image, snap):
            if path.exists():
                path.write_bytes(b"")
    return {**info, "emulator": r.stdout.strip().splitlines()[-2], "inflated_by_firmware_equals_patched": got == app}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("app", type=Path, help="patched decompressed application (patchkit's out/NAME/app.bin)")
    p.add_argument("--out", type=Path)
    p.add_argument("--verify", action="store_true")
    p.add_argument("--verbose", action="store_true")
    a = p.parse_args(argv)
    out = (a.out or WORK / a.app.resolve().parent.name).resolve()
    if ROOT / ".mstarfw" not in out.parents:
        print("error: --out must be below .mstarfw/", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    try:
        app = a.app.read_bytes()
        fitter = Fitter(stock_stream(), app)
        stream, report = fitter.fit(say=(lambda m: print(m, file=sys.stderr)) if a.verbose else lambda *_: None)
        (out / "stream.deflate").write_bytes(stream)
        if a.verify:
            report["verify"] = verify(stream, app, out)
    except NoFit as e:
        print(f"no fit: {e}", file=sys.stderr)
        return 1
    (out / "report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))
    return 0 if report.get("verify", {}).get("inflated_by_firmware_equals_patched", True) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
