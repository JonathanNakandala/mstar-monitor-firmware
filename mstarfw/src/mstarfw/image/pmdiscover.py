"""Discovery of HDCP-key-shaped material in PM 8051 code banks, a SEALED detector.

The detector reads PM bank bytes in memory and emits a verdict and offsets only: where a key-shaped region starts and how long it is, a
[C]/[I]/[U] tag, a small signal count, the code offsets of pointer loads that name it, and whether the other bank holds an identical
region. It never emits, stores or prints a number computed over the bytes of such a region (no distinct-value ratio, entropy, ones fraction,
smoothness or KSV-header position list); the internal thresholds are not outputs either. Reading a statistic over a protected or unknown span
is reading it.

What the detector looks for (qualitative; the thresholds below are the only numbers and are properties of the detector, not of any region):
- a random-like window of at least W bytes: many distinct byte values, about half the bits set, neighbouring bytes unrelated; 8051 code and
  lookup tables of the same size fail one of these filters [C, Dell UP2718Q and the repo images];
- a 5-byte header whose bits satisfy a KSV-style population test; the code names a key start through a pointer built from two immediate loads
  (MOV direct,#hi / MOV direct+-1,#lo), and the body base the same way [C];
- identical bytes at the same address in both banks (Dell, LG), in bank 0 only of KTC and GP27U (compared in memory, never printed)
  [I]; masked all the same.

Detectors, all of which need no per-family table: (a) statistical (sliding window), (b) code reference (pointer-immediate decode),
(c) cross-bank identity. They combine into a score and a [C]/[I]/[U] tag. Every finding is masked (fail safe): the tag says how
sure the tool is that it IS a key, not whether it is masked. False negatives: material shorter than the W-byte floor, low-entropy or encoded
keys, keys outside the PM banks (the main-firmware HDCP partitions are not PM code), and keys inside a window that fails the filters.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import accumulate

from mstarfw.image import pmcore

W = 96  # detection floor in bytes
RATIO_MIN, ONES_LO, ONES_HI, CLOSE_MAX, GAP = 0.93, 0.40, 0.60, 0.25, 32
EXPECTED = 256 * (1 - (255 / 256) ** W)
DMIN = math.ceil(RATIO_MIN * EXPECTED)
KSV_ONES, KSV_LEN, ANCHOR_SPAN = 20, 5, 48
_POP = [bin(i).count("1") for i in range(256)]


@dataclass
class Finding:
    offset: int
    length: int
    ksv_at: list[int] = field(default_factory=list)
    xrefs: list[int] = field(default_factory=list)  # code offsets of the pointer loads that name an address inside the region
    anchor: int | None = None  # pointer target that coincides with a KSV-shaped header: the likely exact start
    mirrored: bool = False  # the other bank holds identical bytes at the same address
    score: int = 0
    confidence: str = "[U]"
    source: str = "discovered"
    label: str = "discovered"

    def as_dict(self) -> dict:
        return {"offset": self.offset, "length": self.length, "end": self.offset + self.length, "confidence": self.confidence, "score": self.score,
                "source": self.source,
                "xref_offsets": self.xrefs, "anchor": self.anchor, "mirrored_in_other_bank": self.mirrored}


def windows(code: bytes) -> tuple[list[int], dict]:
    """Start offsets of every W-byte window that looks random (sliding counts, O(n)), plus the number of windows scanned (a size, not a statistic)."""
    n = len(code)
    if n < W:
        return [], {"windows": 0}
    core = pmcore.native()
    if core is not None:
        return core.pmscan_windows(pmcore.as_bytes(code), W, ONES_LO, ONES_HI, CLOSE_MAX, DMIN), {"windows": n - W + 1}
    close =[0] + list(accumulate(1 if abs(code[i + 1] - code[i]) < 16 else 0 for i in range(n - 1)))
    ones = [0] + list(accumulate(_POP[b] for b in code))
    cnt, distinct, hits = [0] * 256, 0, []
    for i, b in enumerate(code):
        if cnt[b] == 0:
            distinct += 1
        cnt[b] += 1
        if i >= W:
            o = code[i - W]
            cnt[o] -= 1
            if cnt[o] == 0:
                distinct -= 1
        if i < W - 1:
            continue
        s = i - W + 1
        cl = (close[s + W - 1] - close[s]) / (W - 1)
        on = (ones[s + W] - ones[s]) / (8 * W)
        if ONES_LO <= on <= ONES_HI and cl <= CLOSE_MAX:  # the filters, then the distinct count
            if distinct >= DMIN:
                hits.append(s)
    return hits, {"windows": n - W + 1}


def regions(hits: list[int]) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    for s in hits:
        if out and s <= out[-1][1] + GAP:
            out[-1][1] = s + W
        else:
            out.append([s, s + W])
    return [(a, b) for a, b in out]


def xrefs(code: bytes) -> list[tuple[int, int]]:
    """(code offset, target address) for every pointer-like immediate: MOV DPTR,#a ; MOV d,#hi / MOV d+-1,#lo ; MOV Rn,#hi / MOV Rn+-1,#lo."""
    native = pmcore.native()
    if native is not None:
        return native.pmscan_xrefs(pmcore.as_bytes(code))
    out = []
    for i in range(len(code) - 5):
        c = code[i]
        if c == 0x90:
            out.append((i, code[i + 1] << 8 | code[i + 2]))
        elif c == 0x75 and code[i + 3] == 0x75 and abs(code[i + 1] - code[i + 4]) == 1:
            out.append((i, code[i + 2] << 8 | code[i + 5]))
        elif 0x78 <= c <= 0x7F and 0x78 <= code[i + 2] <= 0x7F and abs(c - code[i + 2]) == 1:
            out.append((i, code[i + 1] << 8 | code[i + 3]))
    return out


def ksv_positions(code: bytes, lo: int, hi: int) -> list[int]:
    return [p for p in range(max(lo, 0), min(hi, len(code) - KSV_LEN)) if sum(_POP[b] for b in code[p:p + KSV_LEN]) == KSV_ONES]


SHINGLE = 16


def shingles(w: bytes) -> set[int]:
    """In-memory fingerprints of every 16-byte piece of w (process-local, never printed or stored)."""
    return {hash(w[i:i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)}


def core(w: bytes) -> bytes:
    """The middle of a region: the edges of a superset region hold surrounding code that differs between banks and images."""
    pad = min(40, len(w) // 4)
    return w[pad:len(w) - pad]


def overlap(a: set[int], b: set[int]) -> float:
    return len(a & b) / max(1, min(len(a), len(b)))


def discover_bank(code: bytes, other: bytes | None = None, other_found: list[Finding] | None = None) -> tuple[list[Finding], dict]:
    hits, stats = windows(code)
    xs = xrefs(code)
    found = []
    for s, e in regions(hits):
        f = Finding(s, e - s)
        f.ksv_at = ksv_positions(code, s, s + ANCHOR_SPAN)
        f.xrefs = sorted({i for i, t in xs if s <= t < e})
        starts = {t for _, t in xs}
        f.anchor = next((p for p in f.ksv_at if p in starts), None)
        f.mirrored = other is not None and overlap(shingles(core(code[s:e])), shingles(core(other[s:e]))) >= 0.9
        found.append(f)
    stats["findings"] = len(found)
    return found, stats


def grade(f: Finding, mirror_anchored: bool = False) -> None:
    """Score and tag. A KSV-shaped 5-byte header is cheap evidence (about 1 in 8 positions qualifies), so it counts only when it is the only
    candidate near the region start or when a code pointer names it."""
    ksv = len(f.ksv_at) == 1 or f.anchor is not None
    f.score = 1 + ksv + 2 * (f.anchor is not None) + f.mirrored + (240 <= f.length <= 360)
    strong = f.anchor is not None or (f.mirrored and mirror_anchored)
    f.confidence = "[C]" if strong and f.ksv_at else "[I]" if (ksv or f.mirrored) else "[U]"


def discover_banks(codes: list[bytes]) -> list[tuple[list[Finding], dict]]:
    """Discover in each bank window; the identity check compares each bank with the other one when there are two."""
    res = []
    for i, c in enumerate(codes):
        other = codes[1 - i] if len(codes) == 2 else None
        res.append(discover_bank(c, other))
    for i, (fs, _) in enumerate(res):
        anchored = [g for g in res[1 - i][0] if g.anchor is not None] if len(res) == 2 else []
        for f in fs:
            grade(f, any(g.offset < f.offset + f.length and f.offset < g.offset + g.length for g in anchored))
    return res
