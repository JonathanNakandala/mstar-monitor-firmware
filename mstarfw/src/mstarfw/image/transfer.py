"""Relocation-masked instruction n-gram matching between two firmwares.

Offline, read only: input is
text listings ("addr: mnemonic operands", one instruction per line, as a disassembler
writes them) and a function index; nothing is merged or written here.

Method [I]
  1. Every instruction is normalised (L1): width prefix (`bt.`/`bn.`/`bg.`) and nops dropped, registers kept, immediates
     and memory offsets above 0xff and branch/call targets masked. This is the relocation masking, done on decoded
     instructions instead of bytes.
  2. 4-gram hashes of the other listing are indexed (at most `cap` positions per gram); each source function votes for
     the diagonal (position in other minus position in source). The best diagonal gives the start.
  3. difflib aligns the two instruction streams; coverage = aligned source instructions / source instructions.
  4. Aligned call pairs feed a call-graph pass (repeated three times) that adds matches the vote missed.
Confidence (`confidence`): high needs coverage >= 0.85, a unique best diagonal and >= 12 instructions.

Addresses: listings carry run-time addresses; an index label is run-time address - `LABEL_SHIFT` (0x3800).
"""

from __future__ import annotations

import bisect
import contextlib
import difflib
import gc
import os
import re
from array import array
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

try:  # optional Rust core (mstar-py/README.md); an unusable module is recorded, and only `MSTAR_LISTING_CORE=rust` raises
    from mstar_native import _core as _native

    if not hasattr(_native, "parse_listing"):
        raise ImportError("mstar_native is too old for the listing core: rebuild it")
    _NATIVE_ERROR: str | None = None
except ImportError as exc:  # pragma: no cover - depends on the environment
    _native = None
    _NATIVE_ERROR = f"{type(exc).__name__}: {exc}"

N = 4
LABEL_SHIFT = 0x3800
MIN_COVERAGE = 0.25  # floor for the vote pass
BRANCH = re.compile(r"^(j|jal|jr|jalr|bf|bnf|b(eq|ne|gt|ge|lt|le|gtu|geu|ltu|leu)\w*)$")
MEM = re.compile(r"^(-?0x[0-9a-f]+)\((r\d+)\)$")
HEXI = re.compile(r"^-?0x[0-9a-f]+$")
CONFIDENCE_ORDER = {"high": 3, "medium": 2, "context": 1, "low": 0}


_CORE_CHOICES = ("python", "rust", "auto")
_FORMS = None  # the shared table of masked instruction forms (Rust core): equal ids mean equal forms across listings


def listing_core() -> str:
    """Which core builds a `Listing` now: "python" or "rust". Read from `MSTAR_LISTING_CORE` (`auto` default, `python`, `rust`) on
    every call. `rust` without a usable `mstar_native` raises `ImportError`; `auto` then uses Python, silently."""
    mode = (os.environ.get("MSTAR_LISTING_CORE") or "auto").strip().lower()
    if mode not in _CORE_CHOICES:
        raise ValueError(f"MSTAR_LISTING_CORE must be one of {'|'.join(_CORE_CHOICES)}, got {mode!r}")
    if mode == "python" or (mode == "auto" and _native is None):
        return "python"
    if _native is None:
        raise ImportError(f"MSTAR_LISTING_CORE=rust, but mstar_native is not importable ({_NATIVE_ERROR}); "
                          "build it with: poetry run maturin develop -m mstar-py/Cargo.toml --release")
    return "rust"


def _hash_form(mn: str, ops: list[str]) -> int:
    """The relocation-masked hash of one instruction: registers kept, immediates and offsets above 0xff and branch
    targets masked. Only equality of the result is used."""
    toks = []
    for o in ops:
        m = MEM.match(o)
        if m:
            toks.append(("M", int(m[1], 16) if abs(int(m[1], 16)) <= 0xFF else "K", m[2]))
        elif HEXI.match(o):
            toks.append(int(o, 16) if abs(int(o, 16)) <= 0xFF else "I")
        elif BRANCH.match(mn) and re.fullmatch(r"[0-9a-f]+", o) and not re.fullmatch(r"r\d+", o):
            toks.append("T")
        else:
            toks.append(o)
    return hash((mn, tuple(toks)))


@contextlib.contextmanager
def _gc_paused():
    """The parse and the index allocate millions of lists and ints that never form cycles; the cyclic collector re-scans
    them again and again (a third of the time). Pause it for the duration, restore the caller's setting."""
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was_enabled:
            gc.enable()


def _u32s(buf: bytes) -> list[int]:
    return memoryview(buf).cast("I").tolist() if buf else []


class _LazyOps(Sequence):
    """`Listing.ops` for the Rust core: the operand list of one instruction, split from the listing text on access."""

    def __init__(self, data: bytes, starts: bytes, ends: bytes):
        self._data = data
        self._starts = memoryview(starts).cast("I")
        self._ends = memoryview(ends).cast("I")

    def __len__(self) -> int:
        return len(self._starts)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[k] for k in range(*i.indices(len(self)))]
        s, e = self._starts[i], self._ends[i]  # a memoryview raises IndexError past the end
        return self._data[s:e].decode("ascii").split(",") if s < e else []


class Listing:
    """Parsed listing: parallel arrays of address, mnemonic (width prefix dropped) and operands; nops dropped.

    `hash[i]` is an int that is equal for two instructions exactly when their relocation-masked forms are equal (the aligner
    and the n-gram vote use nothing else). Two cores build it, chosen by `MSTAR_LISTING_CORE` (`listing_core()`), recorded in
    `core`: Python (the default; the masked hash is memoised per distinct instruction text) and Rust (`mstar-listing`: forms
    interned to dense ids, `ops` split lazily). Their `hash` values differ, so listings compared with each other must come from
    the same core; the Rust core raises `ValueError` for input it does not reproduce exactly (non-ASCII text, an address that
    is negative or above 32 bits) rather than quietly switching. `mstarfw.image._pylisting.PyListing` is the original oracle."""

    def __init__(self, lines: Iterable[str]):
        self.core = listing_core()
        if self.core == "rust":
            if not isinstance(lines, (list, tuple)):
                lines = list(lines)
            try:
                data = "\n".join(lines).encode("ascii")
            except UnicodeEncodeError as exc:
                raise ValueError(f"MSTAR_LISTING_CORE=rust cannot parse this listing: listing has non-ASCII text ({exc.reason})") from exc
            with _gc_paused():
                self._init_rust(data)
        else:
            with _gc_paused():
                self._init_python(lines)

    def _init_python(self, lines: Iterable[str]) -> None:
        self.addr: list[int] = []
        self.mn: list[str] = []
        self.ops: list[list[str]] = []
        self.hash: list[int] = []
        seen: dict[str, tuple[str, list[str], int] | None] = {}  # instruction text -> (mnemonic, operands, hash) or None (skipped)
        for line in lines:
            a, _, text = line.partition(": ")
            if text not in seen:
                mn, _, rest = text.strip().partition(" ")
                if mn[:3] in ("bt.", "bn.", "bg."):
                    mn = mn[3:]
                ops = rest.strip().split(",") if rest.strip() else []
                seen[text] = None if not mn or mn.startswith("nop") else (mn, ops, _hash_form(mn, ops))
            known = seen[text]
            if known is None:
                continue
            try:
                self.addr.append(int(a, 16))
            except ValueError:
                continue
            self.mn.append(known[0])
            self.ops.append(list(known[1]))
            self.hash.append(known[2])

    def _init_rust(self, data: bytes) -> None:
        global _FORMS
        if _FORMS is None:
            _FORMS = _native.FormTable()
        try:
            addr, ids, mn_ids, mnemonics, ops_start, ops_end, _ = _native.parse_listing(data, _FORMS)
        except ValueError as exc:
            raise ValueError(f"MSTAR_LISTING_CORE=rust cannot parse this listing: {exc}") from exc
        self.addr = _u32s(addr)
        self.hash = _u32s(ids)
        self.mn = [mnemonics[k] for k in _u32s(mn_ids)]
        self.ops = _LazyOps(data, ops_start, ops_end)

    @classmethod
    def read(cls, path: str | Path) -> "Listing":
        if listing_core() == "rust":
            with open(path, "rb") as f:
                data = f.read()
            self = cls.__new__(cls)
            self.core = "rust"
            with _gc_paused():
                self._init_rust(data)
            return self
        with open(path, encoding="utf-8", errors="replace") as f:
            return cls(f)

    def _h(self, i: int) -> int:
        return _hash_form(self.mn[i], self.ops[i])

    def __len__(self) -> int:
        return len(self.addr)

    def index_of(self, addr: int) -> int | None:
        i = bisect.bisect_left(self.addr, addr)
        return i if i < len(self.addr) and self.addr[i] == addr else None

    def ngram_index(self, cap: int = 6) -> dict[int, list[int]]:
        """position lists by `hash(tuple(hash[i:i+N]))` for the n-grams seen at most `cap` times, in order."""
        with _gc_paused():
            if self.core == "rust":
                grams, offsets, positions = _native.index_ngrams(array("I", self.hash).tobytes(), N, cap)
                it, off, pos = iter(_u32s(grams)), _u32s(offsets), _u32s(positions)
                return {k: pos[a:b] for k, a, b in zip(map(hash, zip(*([it] * N))), off, off[1:])}
            d: dict[int, list[int]] = defaultdict(list)
            h = self.hash
            for i, gram in enumerate(zip(*(h[k:] for k in range(N)))):
                lst = d[hash(gram)]
                if len(lst) <= cap:
                    lst.append(i)
            return {k: v for k, v in d.items() if len(v) <= cap}


@dataclass
class Func:
    """A source function: index label (run-time address - 0x3800), size in bytes, name."""

    label: int
    size: int
    name: str
    subsystem: str = ""


@dataclass
class Match:
    label: int  # source function label
    other_start: int  # run-time address of the counterpart in the other listing
    other_start_idx: int
    other_end_idx: int
    n_src: int  # instructions in the source function
    n_other: int
    coverage: float
    votes: int
    votes2: int
    unique: bool
    method: str  # vote, callgraph, callsite (listing matcher) or bytes (byte-window fallback)
    blocks: list[tuple[int, int, int]] = field(default_factory=list, repr=False)
    src_lo: int = 0
    src_hi: int = 0
    other_end: int | None = None  # run-time address just past the counterpart (None for the byte-window fallback)

    def extent(self, default: int) -> int:
        """Bytes the counterpart spans in the other firmware (`default` when the matcher did not measure it)."""
        return self.other_end - self.other_start if self.other_end is not None and self.other_end > self.other_start else default

    @property
    def other_label(self) -> int:
        return self.other_start - LABEL_SHIFT

    @property
    def confidence(self) -> str:
        return confidence(self)


def confidence(m: Match) -> str:
    c, n = m.coverage, m.n_src
    if m.method == "callsite":
        return "context"
    if m.method == "callgraph":
        return "medium" if c >= 0.8 else "low"
    if m.method == "bytes":
        return "high" if c >= 0.8 and m.votes >= 12 else "medium" if c >= 0.5 else "low"
    if c >= 0.85 and m.unique and n >= 12:
        return "high"
    if c >= 0.6 and (m.unique or n >= 30):
        return "medium"
    return "low"


def _end_addr(other: Listing, idx: int) -> int:
    return other.addr[idx] if idx < len(other.addr) else other.addr[-1] + 4


def match_functions(src: Listing, fns: list[Func], other: Listing, min_cov: float = MIN_COVERAGE) -> dict[int, Match]:
    """label -> Match. Vote on instruction n-grams, then align."""
    oidx = other.ngram_index()
    res: dict[int, Match] = {}
    dh = src.hash
    for fn in fns:
        lo = src.index_of(fn.label + LABEL_SHIFT)
        if lo is None:
            continue
        hi = bisect.bisect_left(src.addr, fn.label + LABEL_SHIFT + fn.size)
        n = hi - lo
        if n < 5:
            continue
        votes: Counter = Counter()
        grams = 0
        for i in range(lo, hi - N + 1):
            grams += 1
            for p in oidx.get(hash(tuple(dh[i:i + N])), ()):
                votes[p - (i - lo)] += 1
        if not votes:
            continue
        (diag, v1), *rest = votes.most_common(2)
        v2 = rest[0][1] if rest else 0
        if v1 < 2 or v1 / max(grams, 1) < 0.15:
            continue
        ws = max(diag - 6, 0)
        we = min(diag + int(n * 1.5) + 24, len(other.hash))
        a = dh[lo:min(hi, lo + 2500)]
        sm = difflib.SequenceMatcher(None, a, other.hash[ws:we], autojunk=False)
        blocks = [bl for bl in sm.get_matching_blocks() if bl.size]
        cov = sum(bl.size for bl in blocks) / len(a)
        if cov < min_cov or not blocks:
            continue
        first, last = blocks[0], blocks[-1]
        o_start = ws + first.b - first.a if first.a < 6 else ws + first.b  # allow a short unmatched head
        o_end = ws + last.b + last.size
        s = max(o_start, 0)
        res[fn.label] = Match(fn.label, other.addr[s], s, o_end, n, o_end - s, round(cov, 3), v1, v2, v1 >= 2 * max(v2, 1), "vote",
                              [(bl.a, bl.b + ws, bl.size) for bl in blocks], lo, hi, _end_addr(other, o_end))
    return res


def aligned_calls(src: Listing, other: Listing, m: Match) -> list[tuple[int, int]]:
    """(source call target, other call target) at aligned jal instructions, run-time addresses."""
    out = []
    for a, b, size in m.blocks:
        for k in range(size):
            di, oi = m.src_lo + a + k, b + k
            if src.mn[di] == "jal" and other.mn[oi] == "jal":
                try:
                    out.append((int(src.ops[di][0], 16), int(other.ops[oi][0], 16)))
                except (ValueError, IndexError):
                    pass
    return out


def callgraph_pass(src: Listing, other: Listing, by_start: dict[int, Func], res: dict[int, Match]) -> int:
    """Pair the callees seen at aligned call instructions and add matches the vote missed (propagation). A callee whose call
    sites agree (>= 3 sites, >= 80%) but whose body differs a lot is added as method `callsite`: the same role in the same
    context, rewritten body. Returns the number added."""
    pairs: dict[int, Counter] = defaultdict(Counter)
    for m in list(res.values()):
        for dt, ot in aligned_calls(src, other, m):
            pairs[dt][ot] += 1
    added = 0
    for dt, ctr in pairs.items():
        fn = by_start.get(dt - LABEL_SHIFT)
        if not fn or fn.label in res:
            continue
        ot, cnt = ctr.most_common(1)[0]
        total = sum(ctr.values())
        oi, di = other.index_of(ot), src.index_of(dt)
        if oi is None or di is None or cnt < 2 or cnt / total < 0.7:
            continue
        context_ok = cnt >= 3 and cnt / total >= 0.8
        hi = bisect.bisect_left(src.addr, dt + fn.size)
        a = src.hash[di:min(hi, di + 2500)]
        sm = difflib.SequenceMatcher(None, a, other.hash[oi:oi + int(len(a) * 1.5) + 24], autojunk=False)
        blocks = [bl for bl in sm.get_matching_blocks() if bl.size]
        cov = sum(bl.size for bl in blocks) / max(len(a), 1)
        bl_abs = [(bl.a, bl.b + oi, bl.size) for bl in blocks]
        if len(a) >= 5 and cov >= 0.5 and blocks:
            last = blocks[-1]
            res[fn.label] = Match(fn.label, ot, oi, oi + last.b + last.size, len(a), last.b + last.size, round(cov, 3), cnt, 0, True,
                                  "callgraph", bl_abs, di, hi, _end_addr(other, oi + last.b + last.size))
            added += 1
        elif context_ok and len(a) >= 5:
            res[fn.label] = Match(fn.label, ot, oi, oi + len(a), len(a), len(a), round(cov, 3), cnt, 0, True, "callsite", bl_abs, di, hi, _end_addr(other, oi + len(a)))
            added += 1
    return added


def transfer_matches(src: Listing, fns: list[Func], other: Listing, min_cov: float = MIN_COVERAGE, passes: int = 3) -> dict[int, Match]:
    """The whole pipeline: vote and align, then `passes` call-graph passes."""
    res = match_functions(src, fns, other, min_cov)
    by_start = {f.label: f for f in fns}
    for _ in range(passes):
        callgraph_pass(src, other, by_start, res)
    return res
