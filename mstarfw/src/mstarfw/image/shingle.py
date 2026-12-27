"""Shingle fingerprints of AEON R2 instruction shape (also used for names transfer).

Pure functions on `bytes`. Nothing here opens an image, a monitor or a file; it only looks at byte content already
in memory. The point is to recognise "the same code" at a different byte offset -- a different firmware version or
family moved it, or a patch's own file inserted bytes earlier -- without needing a real disassembler (mstarfw has
none and adds no dependency for one).

Method
  1. **Instruction length [C from the SLEIGH spec].** `ghidra-aeon/data/languages/aeon.slaspec` defines three token
     widths (`instr16`/`instr24`/`instr32`, i.e. 2/3/4 bytes) and, for each, a `decoder` field that is the top 3
     bits of the token -- which, because every token starts at the same first byte, is simply the top 3 bits of
     that byte for all three widths. `aeon_ORBIS32.sinc` dispatches on it: decoder 0-3 selects `instr24` (`bn.`,
     3 bytes), 4 selects `instr16` (`bt.`, 2 bytes), 5-7 selects `instr32` (`bg.`, 4 bytes). So the length of every
     AEON instruction is fixed by its first byte alone, with no lookahead.
  2. **Opcode skeleton [C positions, I that it is a clean split].** Each token's `opcode` field is the `decoder`
     bits plus 3 more -- again the top 6 bits of the first byte for every width. Every register operand (`rA`/`rD`/
     `rB`/`Ru5`) and every immediate, displacement or branch/call target occupies the remaining bits. A *skeleton
     byte* is one instruction's first byte with its low 2 bits masked to 0: opcode kept, every register and
     immediate/displacement/target masked. (A handful of rare forms repurpose an
     operand-position field as a secondary opcode selector; this coarsens those into "operand", which only makes
     the skeleton slightly less specific for them, never wrong about instruction boundaries.) On a region that is
     not really AEON code -- embedded data, a table -- the same walk still produces a deterministic, order- and
     content-sensitive byte sequence; it is just not an opcode in that case. Either way the skeleton is a stable,
     content-addressed shape to match on.
  3. A *shingle* is a short run of consecutive skeleton bytes (`SHINGLE_K` of them), taken as an opaque token.
  4. A *fingerprint* (`Fingerprint`) is the skeleton-byte sequence captured in an instruction-grid window around an
     offset of interest, plus the byte offset where that window starts.
  5. `score` is the Jaccard overlap of two fingerprints' shingles: 1.0 for identical skeleton bytes (including a
     pure positional shift, which does not change any byte), falling as the content inside the window diverges.
  6. `locate` slides a fingerprint's window over a target buffer (restricted to a byte range when `near`/`radius`
     are given) and returns the best-scoring start offset(s).
"""

from __future__ import annotations

import bisect
from collections import Counter
from dataclasses import dataclass
from typing import Iterator

from mstarfw.image import isacore, matchcore

OPCODE_MASK = 0xFC  # keep the top 6 bits (decoder + 3 more) of an instruction's first byte; mask the rest
SHINGLE_K = 4  # skeleton bytes per shingle token (same order of magnitude as image/transfer.py's instruction N-gram)
WINDOW_BEFORE = 24  # default instructions of context captured before an offset of interest
WINDOW_AFTER = 24  # ... and after it (past the edit's own span)
MAX_INSTR_LEN = 4  # longest AEON encoding (bg., 4 bytes); used only to bound how far a walk may need to look


def instruction_length(first_byte: int) -> int:
    """2, 3 or 4: the AEON instruction length selected by `first_byte`'s top 3 bits (the SLEIGH `decoder` field)."""
    decoder = (first_byte >> 5) & 0b111
    if decoder == 4:
        return 2
    if decoder <= 3:
        return 3
    return 4


def _walk(data: bytes, start: int, end: int) -> Iterator[tuple[int, int]]:
    """(offset, length) of every instruction boundary from `start` (assumed itself a boundary) up to `end`. A
    final instruction that would run past `end` is not yielded (its shape cannot be read in full)."""
    i = start
    while i < end:
        length = instruction_length(data[i])
        if i + length > end:
            return
        yield i, length
        i += length


def align(data: bytes, offset: int, base: int = 0) -> int:
    """The instruction boundary at or before `offset`, walking from `base` (itself assumed a boundary; 0 always is
    for an application or partition's decoded content, which is wall-to-wall from byte 0)."""
    if offset <= base:
        return base
    core = matchcore.native()
    if core is not None and isinstance(data, bytes) and 0 <= base:
        return core.aeon_align(data, offset, base)
    last = base
    limit = min(len(data), offset + MAX_INSTR_LEN)
    for off, _ in _walk(data, base, limit):
        if off > offset:
            break
        last = off
    return last


def skeleton_from(data: bytes, start: int, end: int) -> tuple[list[int], bytes]:
    """Parallel (boundaries, skeleton bytes) from instruction-aligned `start` up to `end`."""
    core = isacore.native()
    if core is not None and isinstance(data, bytes) and 0 <= start and end <= len(data):
        return core.aeon_skeleton(data, start, end, OPCODE_MASK)
    boundaries: list[int] = []
    skel = bytearray()
    for off, _ in _walk(data, start, end):
        boundaries.append(off)
        skel.append(data[off] & OPCODE_MASK)
    return boundaries, bytes(skel)


@dataclass(frozen=True)
class Fingerprint:
    """A shingle fingerprint: `skeleton` is one masked byte per instruction, starting at the instruction boundary
    `start` (a byte offset in whatever buffer it was taken from). `point` is the byte offset of whatever this
    fingerprint was taken *around* (an edit's own offset, say), relative to `start` -- 0 if there is none. `start`
    is only meaningful against the buffer the fingerprint came from, so it is not part of the serialised (`hex`)
    form; `point` is, since it is what a caller needs back after `locate` finds this fingerprint somewhere else
    (`found_start + point` is the relocated position)."""

    start: int
    skeleton: bytes
    point: int = 0

    def hex(self) -> str:
        """The compact form stored in a patch file's `anchor` key: `point` (hex) and the skeleton, colon-separated."""
        return f"{self.point:x}:{self.skeleton.hex()}"

    @classmethod
    def from_hex(cls, text: str, start: int = 0) -> "Fingerprint":
        """Reads back `hex()`'s format; a plain hex string with no ':' is also accepted, with `point` 0."""
        head, sep, tail = text.partition(":")
        return cls(start, bytes.fromhex(tail), int(head, 16)) if sep else cls(start, bytes.fromhex(head), 0)

    def __len__(self) -> int:
        return len(self.skeleton)


def fingerprint(data: bytes, offset: int, length: int = 1, *, before: int = WINDOW_BEFORE, after: int = WINDOW_AFTER,
                base: int = 0) -> Fingerprint:
    """The fingerprint of the instruction-grid window around `[offset, offset + length)`: roughly `before`
    instructions ahead of the boundary at or before `offset`, to `after` instructions past the boundary at or after
    the edit's end. `base` is a known instruction boundary at or before `offset` (0 for the start of an
    application's or a partition's decoded content). `point` is set to `offset - start`, so `found.offset +
    fp.point` is where `offset` itself lands after a successful `locate`."""
    if length < 1:
        length = 1
    end = min(len(data), offset + length + after * MAX_INSTR_LEN)
    boundaries, skel = skeleton_from(data, base, end)
    if not boundaries:
        return Fingerprint(base, b"", 0)
    at = align(data, offset, base)
    i_at = bisect.bisect_right(boundaries, at) - 1
    i0 = max(0, i_at - before)
    i1 = bisect.bisect_left(boundaries, offset + length)
    i1 = min(len(boundaries), i1 + after)
    i1 = max(i1, i0 + 1)
    start = boundaries[i0]
    return Fingerprint(start, skel[i0:i1], offset - start)


def score(a: bytes, b: bytes, k: int = SHINGLE_K) -> float:
    """Confidence in [0, 1] that two skeleton-byte windows are the same code: the Jaccard overlap of their `k`-byte
    shingles. 1.0 when the bytes are identical (including both empty); 0.0 when they share no shingle, or either
    is shorter than `k` and they are not identical."""
    if a == b:
        return 1.0
    if len(a) < k or len(b) < k:
        return 0.0
    ca = Counter(a[i:i + k] for i in range(len(a) - k + 1))
    cb = Counter(b[i:i + k] for i in range(len(b) - k + 1))
    inter = sum((ca & cb).values())
    union = sum((ca | cb).values())
    return inter / union if union else 0.0


@dataclass(frozen=True)
class Candidate:
    offset: int
    score: float


def _fits_native(base: int, near: int | None, radius: int | None, top: int) -> bool:
    """Arguments the Rust `locate` takes; anything else (a negative `top` slices from the end) stays in Python."""
    small = all(v is None or -(1 << 62) < v < (1 << 62) for v in (near, radius))
    return 1 <= SHINGLE_K <= 4 and 0 <= base < (1 << 62) and 0 <= top < (1 << 62) and small


def locate(data: bytes, fp: Fingerprint, *, base: int = 0, near: int | None = None, radius: int | None = None,
          top: int = 1) -> list[Candidate]:
    """The best-scoring byte offset(s) in `data` whose instruction-grid window looks like `fp` (see `score`).
    Walks the whole of `data` from `base` by default; `near`/`radius` restrict the candidates considered to a byte
    range (the walk itself still starts at `base`, since AEON instruction boundaries cannot be found by jumping
    into the middle of the buffer). Ties are broken in favour of the candidate closest to `near` (if given), since
    the usual reason to relocate at all is a small, local shift. Returns at most `top` candidates, best first;
    empty if `fp` is empty or `data` has no instruction at `base`."""
    if not fp.skeleton:
        return []
    core = matchcore.native()
    if core is not None and isinstance(data, bytes) and _fits_native(base, near, radius, top):
        hits = core.shingle_locate(data, fp.skeleton, base, OPCODE_MASK, near, radius, SHINGLE_K, top)
        return [Candidate(off, s) for off, s in hits]
    boundaries, skel = skeleton_from(data, base, len(data))
    w = len(fp.skeleton)
    if len(skel) < w:
        return []
    first = fp.skeleton[0]
    out: list[Candidate] = []
    for i in range(len(skel) - w + 1):
        if skel[i] != first:
            continue
        off = boundaries[i]
        if near is not None and radius is not None and not (near - radius <= off <= near + radius):
            continue
        out.append(Candidate(off, score(fp.skeleton, skel[i:i + w])))
    out.sort(key=lambda c: (-c.score, abs(c.offset - near) if near is not None else 0))
    return out[:top]
