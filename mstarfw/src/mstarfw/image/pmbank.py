"""Bank-level policy for the PM 8051 banks. A SEALED tool: it reads bank bytes in memory and emits counts, verdicts and offsets only.

Why. Discovery (pmdiscover) finds key-shaped regions it can see; "none found" in a bank does not mean "none there". The KTC and GP27U PM
images show it: bank 0 holds the key blob at code 0x0163, bank 1 reports none. So the policy for every bank after bank 0 is fail closed:
a bank-1 byte is released to an output file only if
  (a) it equals the same offset of bank 0 inside the proven common region (the mirror test: bank 0 is already released, so an equal byte adds
      nothing), or
  (b) it is code reachable from the vectors and the far-call stub targets of bank 1, computed here by a flow decode that never enters a key
      mask or a span a pointer load names (a reader's data), and stops at any byte that does not decode.
Everything else in the bank's used code area is masked (filled) and listed as a range in the sidecar. The trailing 0xFF fill after the code end is
not payload (`facts.pm_layout` defines the code end as the end of the last non-0xFF byte) and is left as is.

The mirror test : with the key masks as the mask in BOTH banks, compare bank 1 with bank 0 in memory. Emitted: the end of
the common prefix, the number of differing offsets inside it, a verdict, and (on request) the runs of differing offsets. The Dell's two common
copies differ in 20 hook-thunk bytes [C]; that number is the sanity reference. No bank byte, key byte, hash or statistic over them leaves this module.

Limits [U]: the reachable set can include inline constants of code that the decode walks through; the rule "never include a span a reader names"
and the stop at undecodable bytes reduce that, they do not remove it. A key that no reader names and no decode reaches stays masked (not released).
"""

from __future__ import annotations

from dataclasses import dataclass
from operator import or_

from mstarfw.image import pmcore, pmdiscover

BLOCK = 256  # granularity of the common-prefix scan
EQUAL_MIN = 0.5  # a block belongs to the common prefix when at least this share of its unmasked offsets is equal in both banks
MIN_COMMON = 0x100  # a common prefix shorter than this is "no common region"
MIRROR_MAX = 64  # differing offsets inside the common prefix up to this many keep the verdict "mirrored" (the Dell has 20)
DELL_REFERENCE = 20
NAMED_FLOOR = 0x30  # a pointer-like immediate below the end of the interrupt vector table is a small integer, not a data pointer
NAMED_SPAN = 512  # bytes after a pointer target that a reader may use as data: never part of the reachable set
THUNK_MIN = 3  # a far-call stub is a jump target shared by at least this many `MOV DPTR,#x ; jump` pairs
VECTORS = (0x00, 0x03, 0x0B, 0x13, 0x1B, 0x23, 0x2B)
MAX_STEPS = 200_000

_LEN3 = {0x02, 0x12, 0x10, 0x20, 0x30, 0x43, 0x53, 0x63, 0x75, 0x85, 0x90, 0xD5} | set(range(0xB4, 0xC0))
_LEN2 = ({op for op in range(256) if op & 0x0F == 0x01} | {0x40, 0x50, 0x60, 0x70, 0x80, 0x05, 0x15, 0x25, 0x35, 0x45, 0x55, 0x65, 0x95, 0xC5, 0xE5, 0xF5,
         0x24, 0x34, 0x44, 0x54, 0x64, 0x74, 0x94, 0x42, 0x52, 0x62, 0x72, 0x82, 0x92, 0xA2, 0xB2, 0xC2, 0xD2, 0xA0, 0xB0, 0xC0, 0xD0,
         0x76, 0x77, 0x86, 0x87, 0xA6, 0xA7} | set(range(0x78, 0x80)) | set(range(0x88, 0x90)) | set(range(0xA8, 0xB0)) | set(range(0xD8, 0xE0)))
_COND = {0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0xB4, 0xB5, 0xB6, 0xB7, 0xD5} | set(range(0xB8, 0xC0)) | set(range(0xD8, 0xE0))


def length(op: int) -> int:
    """Instruction length of an 8051 opcode (0xA5 is reserved: handled by the caller)."""
    return 3 if op in _LEN3 else 2 if op in _LEN2 else 1


def step(code: bytes, pc: int) -> tuple[int, str, list[int]] | None:
    """(length, flow, targets) of the instruction at pc; flow is seq, cond, call, jump or end. None for the reserved opcode or a truncated instruction."""
    op = code[pc]
    ln = length(op)
    if op == 0xA5 or pc + ln > len(code):
        return None
    if op in _COND or op == 0x80:
        rel = code[pc + ln - 1]
        tgt = (pc + ln + (rel - 256 if rel > 127 else rel)) & 0xFFFF
        return ln, "jump" if op == 0x80 else "cond", [tgt]
    if op == 0x02:
        return ln, "jump", [code[pc + 1] << 8 | code[pc + 2]]
    if op == 0x12:
        return ln, "call", [code[pc + 1] << 8 | code[pc + 2]]
    if op & 0x1F in (0x01, 0x11):
        return ln, "jump" if op & 0x10 == 0 else "call", [((pc + 2) & 0xF800) | ((op >> 5) << 8) | code[pc + 1]]
    if op in (0x22, 0x32, 0x73):
        return ln, "end", []
    return ln, "seq", []


@dataclass(frozen=True)
class Mirror:
    verdict: str  # mirrored | partial | diverged | no-bank0
    common_end: int  # first code address where the banks stop agreeing (end of the common prefix)
    compared: int  # unmasked offsets compared inside the common prefix
    differing: int  # of those, the offsets that differ (the Dell: 20)
    runs: tuple[tuple[int, int], ...] = ()  # (start, length) of the differing offsets: positions only
    agree: tuple[tuple[int, int], ...] = ()  # (start, end) of every run of blocks, anywhere in the bank, whose unmasked offsets are mostly equal in both banks

    def as_dict(self, offsets: bool = False) -> dict:
        d = {"verdict": self.verdict, "common_end": self.common_end, "compared_offsets": self.compared, "differing_offsets": self.differing,
             "dell_reference_differing": DELL_REFERENCE, "mirror_max": MIRROR_MAX, "agreement_bytes": sum(b - a for a, b in self.agree),
             "agreement_ranges": len(self.agree)}
        if offsets:
            d["differing_runs"] = [list(r) for r in self.runs]
            d["agreement"] = [list(r) for r in self.agree]
        return d


def mirror(w0: bytes | None, w1: bytes, masks, limit: int) -> Mirror:
    """Compare bank 1 with bank 0 in memory over the common prefix, the key masks excluded from both. Counts and offsets only."""
    if w0 is None:
        return Mirror("no-bank0", 0, 0, 0)
    n = min(len(w0), len(w1), limit)
    cm = bytearray(n)
    for o, ln, _ in masks:
        cm[o:o + ln] = b"\x01" * max(0, min(ln, n - o))
    core = pmcore.native()
    if core is not None:
        pos, compared, diff, agree = core.pmscan_mirror(pmcore.as_bytes(w0), pmcore.as_bytes(w1), bytes(cm), n, BLOCK, EQUAL_MIN)
    else:
        pos, compared, diff, agree = _scan(w0, w1, cm, n)
    runs: list[list[int]] = []
    for i in diff:
        if runs and runs[-1][0] + runs[-1][1] == i:
            runs[-1][1] += 1
        else:
            runs.append([i, 1])
    if pos < MIN_COMMON:
        verdict = "diverged"
    elif any(o < pos < o + ln for o, ln, _ in masks) or len(diff) > MIRROR_MAX:  # a mask that straddles the end of the common prefix is not proven
        verdict = "partial"
    else:
        verdict = "mirrored"
    return Mirror(verdict, pos, compared, len(diff), tuple((a, b) for a, b in runs), tuple((a, b) for a, b in agree))


def _scan(w0: bytes, w1: bytes, cm: bytearray, n: int):
    """The positions `mirror` needs: (end of the common prefix, offsets compared, differing offsets, agreeing block runs)."""
    pos, prefix, agree, last = 0, True, [], 0
    while pos < n:
        end = min(pos + BLOCK, n)
        cmp = eq = 0
        for i in range(pos, end):
            if not cm[i]:
                cmp += 1
                eq += w0[i] == w1[i]
        if cmp and eq / cmp < EQUAL_MIN:
            prefix = False
        elif cmp:
            if agree and agree[-1][1] == pos:
                agree[-1][1] = end
            else:
                agree.append([pos, end])
        if prefix:
            last = end
        pos = end
    pos = last
    while pos < n and (cm[pos] or w0[pos] == w1[pos]):
        pos += 1
    diff = [i for i in range(pos) if not cm[i] and w0[i] != w1[i]]
    compared = sum(1 for i in range(pos) if not cm[i])
    return pos, compared, diff, agree


def stubs(code: bytes, ranges, limit: int, cm: bytearray, agree: bytearray) -> dict[int, tuple[int, int]]:
    """Far-call thunks `MOV DPTR,#target ; LJMP/AJMP stub` found in the agreement ranges: {start: (target, length of the pair)}. Only a jump
    destination shared by THUNK_MIN or more pairs counts as a stub, and only a target outside the agreement ranges (the banked area) is accepted.
    (A reader that loads a data pointer is followed by a call or a use of DPTR, not by a jump to a shared stub.)"""
    found: dict[int, tuple[int, int, int]] = {}
    for i in (i for lo, hi in ranges for i in range(lo, min(hi, len(code) - 6))):
        if code[i] != 0x90 or any(cm[i:i + 3]):
            continue
        op = code[i + 3]
        if op == 0x02:
            dest, jl = code[i + 4] << 8 | code[i + 5], 3
        elif op & 0x1F == 0x01:
            dest, jl = ((i + 5) & 0xF800) | ((op >> 5) << 8) | code[i + 4], 2
        else:
            continue
        target = code[i + 1] << 8 | code[i + 2]
        if target < limit and not agree[target]:
            found[i] = (target, 3 + jl, dest)
    by_dest: dict[int, set[int]] = {}
    for _, (t, _, d) in found.items():
        by_dest.setdefault(d, set()).add(t)
    return {i: (t, ln) for i, (t, ln, d) in found.items() if len(by_dest[d]) >= THUNK_MIN}


def reachable(code: bytes, seeds: list[int], blocked: bytearray, limit: int) -> tuple[bytearray, set[int]]:
    """Mark the bytes of every instruction reachable from `seeds` by flow decode. A path ends at a blocked byte, a reserved opcode, a truncated
    instruction, a return, `JMP @A+DPTR` or an instruction already visited. Jump targets are followed, calls continue after the call.
    Returns the marked bytes and the set of instruction starts."""
    core = pmcore.native()
    if core is not None and 0 <= limit <= len(code):
        got, starts = core.pmscan_reachable(pmcore.as_bytes(code), [s for s in seeds if 0 <= s < limit], bytes(blocked), limit, MAX_STEPS,
                                            bytes(length(op) for op in range(256)), bytes(op in _COND for op in range(256)))
        return bytearray(got), set(starts)
    mark = bytearray(limit)
    seen: set[int] = set()
    work = [s for s in seeds if 0 <= s < limit]
    steps = 0
    while work and steps < MAX_STEPS:
        pc = work.pop()
        while 0 <= pc < limit and pc not in seen and steps < MAX_STEPS:
            steps += 1
            r = step(code, pc)
            if r is None:
                break
            ln, flow, targets = r
            if pc + ln > limit or any(blocked[pc:pc + ln]):
                break
            seen.add(pc)
            mark[pc:pc + ln] = b"\x01" * ln
            work.extend(t for t in targets if t < limit)
            if flow in ("jump", "end"):
                break
            pc += ln
    return mark, seen


@dataclass(frozen=True)
class Policy:
    mirror: Mirror
    allow: tuple[tuple[int, int], ...]  # (start, end) code ranges released because reachable
    withheld: tuple[tuple[int, int, str], ...]  # (offset, length, label): masked bank-level spans
    stubs: int  # far-call thunks found
    named: int  # distinct pointer targets in the banked area that block the decode
    released: int  # bytes of the used code area that stay in the output
    used: int  # the used code area (code end)

    def as_dict(self, offsets: bool = False) -> dict:
        d = {"mirror": self.mirror.as_dict(offsets), "far_call_stubs": self.stubs, "reader_named_targets": self.named, "reachable_ranges": len(self.allow),
             "withheld_ranges": len(self.withheld), "withheld_bytes": sum(n for _, n, _ in self.withheld), "released_bytes": self.released,
             "used_bytes": self.used}
        if offsets:
            d["reachable"] = [[a, b] for a, b in self.allow]
            d["withheld"] = [[o, n] for o, n, _ in self.withheld]
        return d


def _runs(mark, lo: int, hi: int, want: int) -> list[tuple[int, int]]:
    core = pmcore.native()
    if core is not None:
        return core.pmscan_runs(pmcore.as_bytes(mark), lo, hi, want)
    out, i = [], lo
    while i < hi:
        if mark[i] == want:
            j = i
            while j < hi and mark[j] == want:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def analyse(index: int, w0: bytes | None, w1: bytes, code_end: int, masks) -> Policy:
    """The bank-level policy for bank `index` >= 1 (w0 is bank 0 or None). `masks` are the key masks of this bank, `code_end` its used code area."""
    n = min(len(w1), code_end)
    cm = bytearray(n)
    for o, ln, _ in masks:
        cm[o:o + ln] = b"\x01" * max(0, min(ln, n - o))
    m = mirror(w0, w1, masks, code_end)
    ag = bytearray(n)
    for a, b in m.agree:
        ag[a:b] = b"\x01" * (b - a)
    st = stubs(w1, m.agree, n, cm, ag)
    stub_bytes = bytearray(n)
    for i, (_, ln) in st.items():
        stub_bytes[i:i + ln] = b"\x01" * ln
    targets = {t for t, _ in st.values()}
    seeds = [v for v in VECTORS if v < n and (w1[v] in (0x02, 0x22, 0x32, 0x80) or w1[v] & 0x1F == 0x01)] + sorted(targets)
    # pass 1: the decode with only the key masks blocked finds the pointer loads that sit in reachable code; a load whose target is not itself a
    # reachable instruction start names data (a reader's table, string or key), and the span after it is blocked in pass 2
    _, starts = reachable(w1, seeds, cm, n)
    named = {t for i, t in pmdiscover.xrefs(w1[:n]) if i in starts and NAMED_FLOOR <= t < n and not ag[t] and t not in targets and t not in starts}
    blocked = bytearray(cm)
    for t in named:
        blocked[t:min(t + NAMED_SPAN, n)] = b"\x01" * (min(t + NAMED_SPAN, n) - t)
    mark, _ = reachable(w1, seeds, blocked, n)
    ok = _released(cm, mark, stub_bytes, ag, w0, w1, n)
    label = f"bank {index}: not equal to bank 0 and not code-reachable"
    withheld = tuple((a, b - a, label) for a, b in _runs(bytes(map(or_, cm, ok)), 0, n, 0))  # neither masked nor released
    allow = tuple(_runs(bytes(map(or_, mark, stub_bytes[:n])), 0, n, 1))
    return Policy(m, allow, withheld, len(st), len(named), sum(ok), n)


def _released(cm: bytearray, mark: bytearray, stub_bytes: bytearray, ag: bytearray, w0: bytes | None, w1: bytes, n: int) -> bytes:
    """One byte per offset below n: 1 when it is outside the key masks and reachable, a stub, or an agreeing byte equal to bank 0."""
    core = pmcore.native()
    if core is not None:
        return core.pmscan_released(bytes(cm), bytes(mark), bytes(stub_bytes), bytes(ag), pmcore.as_bytes(w0 or b""), pmcore.as_bytes(w1), n)
    ok = bytearray(n)
    for i in range(n):
        if not cm[i] and (mark[i] or stub_bytes[i] or (ag[i] and w0 is not None and w0[i] == w1[i])):
            ok[i] = 1
    return bytes(ok)
