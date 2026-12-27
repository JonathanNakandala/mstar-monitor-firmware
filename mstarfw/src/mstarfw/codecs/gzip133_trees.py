"""Blocks and Huffman trees for `_pygzip133`: altered source, zlib 1.3.1's `trees.c` rewritten in Python.

Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler. Not the original software; the licence and the list of changes
are at the top of `_pygzip133.py`.
"""

from __future__ import annotations

MIN_MATCH, MAX_MATCH = 3, 258
MAX_BITS = 15  # longest code
MAX_BL_BITS = 7  # longest bit length code
LITERALS = 256
END_BLOCK = 256
L_CODES = LITERALS + 1 + 29
D_CODES = 30
BL_CODES = 19
REP_3_6, REPZ_3_10, REPZ_11_138 = 16, 17, 18  # repeat the previous length, or a zero length, so many times
STORED_BLOCK, STATIC_TREES, DYN_TREES = 0, 1, 2
TRUNCATE_CHECK = 0x1000  # how often `Trees.tally` looks whether the block should end early

EXTRA_LBITS = [0] * 8 + [n for n in (1, 2, 3, 4, 5) for _ in range(4)] + [0]
EXTRA_DBITS = [0, 0] + [n for n in range(14) for _ in range(2)]
EXTRA_BLBITS = [0] * 16 + [2, 3, 7]
BL_ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)  # least likely last


def gen_codes(lengths: list[int], bl_count: list[int]) -> list[int]:
    """The code of every element from its length, bit-reversed for output."""
    next_code, code = [0] * (MAX_BITS + 1), 0
    for bits in range(1, MAX_BITS + 1):
        code = code + bl_count[bits - 1] << 1
        next_code[bits] = code
    codes = []
    for length in lengths:
        codes.append(int(f"{next_code[length]:0{length}b}"[::-1], 2) if length else 0)
        next_code[length] += 1
    return codes


def _spread(extra_bits: list[int]) -> tuple[list[int], list[int]]:
    """The code of every value, and the first value of every code."""
    codes, base = [], []
    for code, extra in enumerate(extra_bits):
        base.append(len(codes))
        codes += [code] * (1 << extra)
    return codes, base


LENGTH_CODE, BASE_LENGTH = _spread(EXTRA_LBITS[:-1])
LENGTH_CODE[-1] = len(BASE_LENGTH)  # length 258 has a code of its own
BASE_LENGTH.append(MAX_MATCH - MIN_MATCH)
DIST_CODE, BASE_DIST = _spread(EXTRA_DBITS)
STATIC_L_LENGTHS = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8
STATIC_L_CODES = gen_codes(STATIC_L_LENGTHS, [0] * 7 + [24, 152, 112] + [0] * 6)
STATIC_D_LENGTHS = [5] * D_CODES
STATIC_D_CODES = gen_codes(STATIC_D_LENGTHS, [0] * 5 + [D_CODES] + [0] * 10)


class Tree:
    """One of the three trees: its frequencies, and after `build` the length and code of every element."""

    def __init__(self, static: list[int] | None, extra_bits: list[int], extra_base: int, max_length: int):
        self.static, self.max_length = static, max_length
        self.elems = extra_base + len(extra_bits)
        self.extra = [0] * extra_base + extra_bits
        self.freq = [0] * self.elems
        self.lengths: list[int] = []
        self.codes: list[int] = []
        self.max_code = 0

    def build(self) -> tuple[int, int]:
        """Set `lengths`, `codes` and `max_code`; returns the bits its symbols take, and take with the static tree."""
        freq = self.freq + [0] * self.elems
        depth, dad = [0] * len(freq), [0] * len(freq)
        used = [n for n in range(self.elems) if freq[n]]
        forced = []
        while len(used) < 2:  # inflaters want two codes even if one would do
            node = used[-1] + 1 if used and used[-1] < 2 else 0
            used.append(node)
            forced.append(node)
            freq[node] = 1
        self.max_code = max(used)

        heap = [0, *used]

        def pqdownheap(k: int) -> None:
            v, last = heap[k], len(heap) - 1
            key = freq[v], depth[v]
            while (j := k << 1) <= last:
                if j < last and (freq[heap[j + 1]], depth[heap[j + 1]]) <= (freq[heap[j]], depth[heap[j]]):
                    j += 1
                if key <= (freq[heap[j]], depth[heap[j]]):
                    break
                heap[k] = heap[j]
                k = j
            heap[k] = v

        for k in range(len(used) // 2, 0, -1):
            pqdownheap(k)
        node, taken = self.elems, []  # `taken`: every node, lowest frequency first
        while len(heap) > 2:
            n, heap[1] = heap[1], heap[-1]
            heap.pop()
            pqdownheap(1)
            m = heap[1]
            taken += (n, m)
            freq[node] = freq[n] + freq[m]
            depth[node] = max(depth[n], depth[m]) + 1
            dad[n] = dad[m] = node
            heap[1] = node
            node += 1
            pqdownheap(1)

        lengths, bl_count = self._gen_bitlen(taken, dad)
        self.lengths = lengths[:self.elems]
        self.codes = gen_codes(self.lengths, bl_count)
        # a code that was only made up is not sent and costs nothing
        cost = [(f, x, n) for n, (f, x) in enumerate(zip(freq, self.extra, strict=False)) if f and n not in forced]
        opt_len = sum(f * (x + self.lengths[n]) for f, x, n in cost)
        return opt_len, sum(f * (x + self.static[n]) for f, x, n in cost) if self.static else 0

    def _gen_bitlen(self, taken: list[int], dad: list[int]) -> tuple[list[int], list[int]]:
        """Bit lengths, none longer than `max_length`, and how many codes have each."""
        lengths, bl_count = [0] * len(dad), [0] * (MAX_BITS + 1)
        overflow = 0
        for n in reversed(taken):  # from the root down, whose own length stays 0
            bits = lengths[dad[n]] + 1
            if bits > self.max_length:
                bits = self.max_length
                overflow += 1
            lengths[n] = bits
            if n < self.elems:
                bl_count[bits] += 1
        if overflow <= 0:
            return lengths, bl_count
        while overflow > 0:
            bits = self.max_length - 1
            while not bl_count[bits]:
                bits -= 1
            bl_count[bits] -= 1  # one leaf moves down the tree
            bl_count[bits + 1] += 2  # and one code that was too long becomes its brother
            bl_count[self.max_length] -= 1
            overflow -= 2
        leaves = (n for n in taken if n < self.elems)
        for bits in range(self.max_length, 0, -1):
            for _ in range(bl_count[bits]):
                lengths[next(leaves)] = bits
        return lengths, bl_count


def runs(lengths: list[int]):
    """How the header of a block sends a list of bit lengths: (code, extra value, number of extra bits)."""
    prevlen, count = None, 0
    max_count, min_count = (7, 4) if lengths[0] else (138, 3)
    for curlen, nextlen in zip(lengths, [*lengths[1:], None], strict=True):
        count += 1
        if count < max_count and curlen == nextlen:
            continue
        if count < min_count:
            yield from [(curlen, 0, 0)] * count
        elif curlen:
            if curlen != prevlen:
                yield curlen, 0, 0
                count -= 1
            yield REP_3_6, count - 3, 2
        elif count <= 10:
            yield REPZ_3_10, count - 3, 3
        else:
            yield REPZ_11_138, count - 11, 7
        prevlen, count = curlen, 0
        max_count, min_count = (138, 3) if nextlen == 0 else (6, 3) if curlen == nextlen else (7, 4)


class Trees:
    """Counts the symbols of a block and writes it in the shortest of the three forms."""

    def __init__(self, sym_end: int):
        self.sym_end = sym_end
        self.pending = bytearray()
        self.bi_buf = self.bi_valid = 0
        self.init_block()

    def init_block(self) -> None:
        self.l_tree = Tree(STATIC_L_LENGTHS, EXTRA_LBITS, LITERALS + 1, MAX_BITS)
        self.d_tree = Tree(STATIC_D_LENGTHS, EXTRA_DBITS, 0, MAX_BITS)
        self.bl_tree = Tree(None, EXTRA_BLBITS, 0, MAX_BL_BITS)
        self.l_tree.freq[END_BLOCK] = 1
        self.sym_buf: list[tuple[int, int]] = []
        self.matches = 0

    def tally(self, dist: int, lc: int, block_len: int) -> bool:
        """Record a match (distance, length minus 3) or a byte (distance 0); true if the block must end now.

        Stock streams end a block after a multiple of 4,096 symbols if fewer than half of them are matches and it is
        estimated at under half the `block_len` bytes of input (a byte per symbol, 5 and the extra bits per distance).
        Older releases of zlib had such a rule as a compile-time option, `TRUNCATE_BLOCK`."""
        self.sym_buf.append((dist, lc))
        if dist:
            self.matches += 1
            self.l_tree.freq[LENGTH_CODE[lc] + LITERALS + 1] += 1
            self.d_tree.freq[DIST_CODE[dist - 1]] += 1
        else:
            self.l_tree.freq[lc] += 1
        symbols = len(self.sym_buf)
        if symbols % TRUNCATE_CHECK == 0 and self.matches < symbols // 2:
            dist_bits = sum(f * (5 + extra) for f, extra in zip(self.d_tree.freq, EXTRA_DBITS, strict=True))
            if symbols * 8 + dist_bits >> 3 < block_len // 2:
                return True
        return symbols == self.sym_end

    def flush_block(self, buf: bytes | None, stored_len: int, last: bool) -> None:
        """Write the block. `buf` is the input it covers, or None if that has left the window."""
        l_tree, d_tree, bl_tree = self.l_tree, self.d_tree, self.bl_tree
        l_opt, l_static = l_tree.build()
        d_opt, d_static = d_tree.build()
        header = [run for t in (l_tree, d_tree) for run in runs(t.lengths[:t.max_code + 1])]
        for code, _, _ in header:
            bl_tree.freq[code] += 1
        bl_opt, _ = bl_tree.build()
        blcodes = max([4] + [rank + 1 for rank, code in enumerate(BL_ORDER) if bl_tree.lengths[code]])
        opt_lenb = l_opt + d_opt + bl_opt + 3 * blcodes + 5 + 5 + 4 + 3 + 7 >> 3
        static_lenb = l_static + d_static + 3 + 7 >> 3

        if buf is not None and stored_len <= 0xFFFF and stored_len + 4 <= min(opt_lenb, static_lenb):
            self.send_bits((STORED_BLOCK << 1) + last, 3)
            self.bi_windup()
            self.pending += stored_len.to_bytes(2, "little") + (stored_len ^ 0xFFFF).to_bytes(2, "little") + buf
        elif static_lenb <= opt_lenb:
            self.send_bits((STATIC_TREES << 1) + last, 3)
            self.compress_block(STATIC_L_CODES, STATIC_L_LENGTHS, STATIC_D_CODES, STATIC_D_LENGTHS)
        else:
            self.send_bits((DYN_TREES << 1) + last, 3)
            self.send_bits(l_tree.max_code + 1 - 257, 5)
            self.send_bits(d_tree.max_code + 1 - 1, 5)
            self.send_bits(blcodes - 4, 4)
            for code in BL_ORDER[:blcodes]:
                self.send_bits(bl_tree.lengths[code], 3)
            for code, extra, bits in header:
                self.send_bits(bl_tree.codes[code], bl_tree.lengths[code])
                self.send_bits(extra, bits)
            self.compress_block(l_tree.codes, l_tree.lengths, d_tree.codes, d_tree.lengths)
        if last:
            self.bi_windup()
        self.init_block()

    def compress_block(self, l_codes: list[int], l_lengths: list[int], d_codes: list[int], d_lengths: list[int]) -> None:
        send_bits = self.send_bits
        for dist, lc in self.sym_buf:
            if dist == 0:
                send_bits(l_codes[lc], l_lengths[lc])
                continue
            code = LENGTH_CODE[lc]
            send_bits(l_codes[code + LITERALS + 1], l_lengths[code + LITERALS + 1])
            send_bits(lc - BASE_LENGTH[code], EXTRA_LBITS[code])
            code = DIST_CODE[dist - 1]
            send_bits(d_codes[code], d_lengths[code])
            send_bits(dist - 1 - BASE_DIST[code], EXTRA_DBITS[code])
        send_bits(l_codes[END_BLOCK], l_lengths[END_BLOCK])

    def send_bits(self, value: int, length: int) -> None:
        self.bi_buf |= value << self.bi_valid
        self.bi_valid += length
        if self.bi_valid >= 64:
            self.pending += (self.bi_buf & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")
            self.bi_buf >>= 64
            self.bi_valid -= 64

    def bi_windup(self) -> None:
        """Write out the bit buffer up to a byte boundary."""
        self.pending += self.bi_buf.to_bytes((self.bi_valid + 7) // 8, "little")
        self.bi_buf = self.bi_valid = 0
