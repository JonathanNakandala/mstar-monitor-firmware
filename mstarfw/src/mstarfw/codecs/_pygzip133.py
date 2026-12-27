"""The makers' compressor in plain Python: an altered version of zlib, used where the Rust one is not installed.

This is altered source. It is zlib 1.3.1's `deflate.c` (here) and `trees.c` (`gzip133_trees.py`), Copyright (C) 1995-2024
Jean-loup Gailly and Mark Adler, rewritten in Python and cut down to lazy matching at levels 4 to 9. It is not the
original software; zlib's licence follows below. The name says which format it reproduces, the output of GNU gzip 1.3.3.

Where it differs from zlib on purpose, because the streams in stock firmware do:

* Blocks end after 32,767 symbols, or earlier at a multiple of 4,096 (`Trees.tally` in `gzip133_trees.py`).
* zlib stops comparing where the input ends. Here a comparison always covers 258 bytes. In the last 258 bytes of the
  input it runs on into what the 64 KiB window still holds from earlier, and the longest match counted that way wins;
  its length is then cut to the input. So the window is kept as a C program would have it: zeros where nothing was
  written, old input behind the newest until it is written over, no slide once all input is read. (What a comparison finds
  past the end of the window, zeros, is no observation: no stock stream depends on it.)

The Rust crate `emulator-rs/crates/mstar-gzip133` is adapted from zlib in the same way; the tests compare the two.

  This software is provided 'as-is', without any express or implied
  warranty.  In no event will the authors be held liable for any damages
  arising from the use of this software.

  Permission is granted to anyone to use this software for any purpose,
  including commercial applications, and to alter it and redistribute it
  freely, subject to the following restrictions:

  1. The origin of this software must not be misrepresented; you must not
     claim that you wrote the original software. If you use this software
     in a product, an acknowledgment in the product documentation would be
     appreciated but is not required.
  2. Altered source versions must be plainly marked as such, and must not be
     misrepresented as being the original software.
  3. This notice may not be removed or altered from any source distribution.

  Jean-loup Gailly        Mark Adler
  jloup@gzip.org          madler@alumni.caltech.edu
"""

from __future__ import annotations

from mstarfw.codecs.gzip133_trees import MAX_MATCH, MIN_MATCH, Trees

W_SIZE = 0x8000
W_MASK = W_SIZE - 1
WINDOW_SIZE = 2 * W_SIZE
HASH_MASK = 0x7FFF
HASH_SHIFT = 5
NIL = 0  # end of a hash chain; also position 0 of the window, where a match is therefore never found
MIN_LOOKAHEAD = MAX_MATCH + MIN_MATCH + 1
MAX_DIST = W_SIZE - MIN_LOOKAHEAD
TOO_FAR = 4096  # a match of length 3 is not worth it beyond this distance
LIT_BUFSIZE = 0x8000  # a block ends one symbol before the buffer is full

# level: (good_length, max_lazy, nice_length, max_chain)
CONFIGURATION_TABLE = {
    4: (4, 4, 16, 16),
    5: (8, 16, 32, 32),
    6: (8, 16, 128, 128),
    7: (8, 32, 128, 256),
    8: (32, 128, 258, 1024),
    9: (32, 258, 258, 4096),
}


class DeflateState:
    """The sliding window and its hash chains."""

    def __init__(self, data: bytes, level: int):
        self.good_length, self.max_lazy, self.nice_length, self.max_chain = CONFIGURATION_TABLE[level]
        self.data = data
        self.next_in = 0
        self.window = bytearray(WINDOW_SIZE + MAX_MATCH)  # behind the window: zeros, for comparisons that run past it
        self.prev = [NIL] * W_SIZE
        self.head = [NIL] * (HASH_MASK + 1)
        self.block_start = 0  # negative once the start of the block has left the window
        self.strstart = 0
        self.match_start = 0
        self.lookahead = 0
        self.trees = Trees(LIT_BUFSIZE - 1)

    def deflate_slow(self) -> bytes:
        """Compress everything. A match is only used if the next position has no longer one."""
        trees, window, prev, head = self.trees, self.window, self.prev, self.head
        match_available = False
        match_length = MIN_MATCH - 1
        while True:
            if self.lookahead < MIN_LOOKAHEAD:
                self.fill_window()
                if self.lookahead == 0:
                    break
            strstart = self.strstart
            hash_head = NIL
            if self.lookahead >= MIN_MATCH:
                ins_h = (window[strstart] << 2 * HASH_SHIFT ^ window[strstart + 1] << HASH_SHIFT
                         ^ window[strstart + 2]) & HASH_MASK
                prev[strstart & W_MASK] = hash_head = head[ins_h]
                head[ins_h] = strstart

            prev_length, prev_match = match_length, self.match_start
            match_length = MIN_MATCH - 1
            if hash_head != NIL and prev_length < self.max_lazy and strstart - hash_head <= MAX_DIST:
                match_length = self.longest_match(hash_head, prev_length)
                if match_length == MIN_MATCH and strstart - self.match_start > TOO_FAR:
                    match_length = MIN_MATCH - 1

            if prev_length >= MIN_MATCH and match_length <= prev_length:
                # the previous match was the better one; it started one byte back
                bflush = trees.tally(strstart - 1 - prev_match, prev_length - MIN_MATCH, strstart - self.block_start)
                max_insert = strstart + self.lookahead - MIN_MATCH
                self.insert_strings(strstart + 1, min(max_insert, strstart + prev_length - 2) + 1)
                self.lookahead -= prev_length - 1
                self.strstart += prev_length - 1
                match_available = False
                match_length = MIN_MATCH - 1
                if bflush:
                    self.flush_block(False)
            else:
                # no match one byte back, or a shorter one: that byte goes out as it is
                if match_available and trees.tally(0, window[strstart - 1], strstart - self.block_start):
                    self.flush_block(False)
                match_available = True
                self.strstart += 1
                self.lookahead -= 1
        if match_available:
            trees.tally(0, window[self.strstart - 1], self.strstart - self.block_start)
        self.flush_block(True)
        return bytes(trees.pending)

    def flush_block(self, last: bool) -> None:
        buf = bytes(self.window[self.block_start:self.strstart]) if self.block_start >= 0 else None
        self.trees.flush_block(buf, self.strstart - self.block_start, last)
        self.block_start = self.strstart

    def insert_strings(self, start: int, stop: int) -> None:
        """Enter the strings at `start` to `stop - 1`, all inside one match, in the dictionary."""
        window, prev, head = self.window, self.prev, self.head
        ins_h = window[start] << HASH_SHIFT ^ window[start + 1]
        for pos in range(start, stop):
            ins_h = (ins_h << HASH_SHIFT ^ window[pos + 2]) & HASH_MASK
            prev[pos & W_MASK] = head[ins_h]
            head[ins_h] = pos

    def fill_window(self) -> None:
        """Read input until there is enough ahead or no more; make room first if the window is nearly full."""
        while self.next_in < len(self.data):
            if self.strstart >= W_SIZE + MAX_DIST:
                self.window[:W_SIZE] = self.window[W_SIZE:WINDOW_SIZE]
                self.match_start -= W_SIZE
                self.strstart -= W_SIZE
                self.block_start -= W_SIZE
                for table in (self.head, self.prev):  # positions that leave the window end their chain
                    table[:] = [pos - W_SIZE if pos >= W_SIZE else NIL for pos in table]
            end = self.strstart + self.lookahead
            read = self.data[self.next_in:self.next_in + WINDOW_SIZE - end]
            self.window[end:end + len(read)] = read
            self.next_in += len(read)
            self.lookahead += len(read)
            if self.lookahead >= MIN_LOOKAHEAD:
                return

    def longest_match(self, cur_match: int, prev_length: int) -> int:
        """The longest match for the string at `strstart` on the chain from `cur_match`, if longer than `prev_length`:
        sets `match_start` and returns the length. Else returns `prev_length`."""
        window, prev = self.window, self.prev
        strstart, nice_length = self.strstart, self.nice_length
        scan = int.from_bytes(window[strstart:strstart + MAX_MATCH], "little")
        limit = max(strstart - MAX_DIST, NIL)
        best_len = prev_length
        scan_end1, scan_end = window[strstart + best_len - 1], window[strstart + best_len]
        chain_length = self.max_chain >> 2 if prev_length >= self.good_length else self.max_chain
        while True:
            # the bytes that would make it longer come first, they differ most often
            if window[cur_match + best_len] == scan_end and window[cur_match + best_len - 1] == scan_end1:
                differ = scan ^ int.from_bytes(window[cur_match:cur_match + MAX_MATCH], "little")
                length = (differ & -differ).bit_length() - 1 >> 3 if differ else MAX_MATCH
                if length > best_len:
                    self.match_start, best_len = cur_match, length
                    if length >= nice_length:
                        break
                    scan_end1, scan_end = window[strstart + best_len - 1], window[strstart + best_len]
            cur_match = prev[cur_match & W_MASK]
            chain_length -= 1
            if cur_match <= limit or not chain_length:
                break
        return min(best_len, self.lookahead)


def compress(data: bytes, level: int = 9) -> bytes:
    """`data` as a raw DEFLATE stream, as the makers' compressor writes it at `level` (4 to 9; `KeyError` for others)."""
    return DeflateState(bytes(data), level).deflate_slow()
