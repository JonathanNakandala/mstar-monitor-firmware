"""Pin pass: restore the stock boot and trailer CRC-32 words of an edited image with four spare bytes each.

An EXPLICIT OPT-IN (`pin(..., opt_in=True)`; there is no default). mstarfw's builder computes every checked word
honestly (`fields.apply`); a pin pass instead keeps the stock words and makes the CRCs of the edited content EQUAL them
by writing dead spare bytes, so sectors holding the boot descriptor (0x10000) and the trailer (0x2c2000) stay identical to
stock. It is a joint GF(2) solve: the CRC is affine in the spare bytes, so 32 bits per CRC are found by elimination.

What it may change: only bytes of a ledger site (the stock stream remainder after a SHRUNK application or partition
stream, which the loader's inflater never reads; optionally, by name in `extra_sites`, zero runs the loader copies but no code
reads, see EXTRA_SITES), plus the CRC-16 word of each compressed partition it edits. What it never touches: the boot area, descriptor and trailer words,
the trailer text and signature, Secure R2 0109, key partitions 0817/0827, any sealed or computed region. It does not
recompute or patch a signature; if one covers changed bytes it is stale, and `PinResult.statement` says so. Reports
carry offsets, lengths and sha256 prefixes, never bytes. The solver is deterministic (ledger order, first solution).

SHRUNK STREAMS AND THE DESCRIPTOR (settled with evidence). The pin pass leaves the descriptor, the image-length word at
prefix+0x114a, the size word at the slot end and the trailer exactly as stock, and the verifier (`verify.py`) accepts that layout. Why
this is what the loader needs: stage 2 does not derive the application length from the DEFLATE stream. It reads the image length
from prefix+0x114a (listing 0x5403..0x5407), passes length-6 as the source length (0x5448), reads the inflated-size word from the
SLOT END (0x540a..0x5437) and calls the inflater (0x5450, function 0x504c), whose return value it ignores
(0x5454). The inflater stops at the
final block, so bytes between a shorter stream and the slot tail are never read. The boot CRC-32 covers [prefix, descriptor+0xc)
(0x5238..0x52e8; loader_emu.boot), i.e. the whole slot including those dead bytes: this is why they can be solved for. The
descriptor words +0x8, +0xc and the length word therefore describe the SLOT and stay stock; the size word is the inflated length,
which a same-content edit does not change. If a patch changes the INFLATED size, the slot tail word must change too: this pass
refuses that (the word is a computed field outside its ledger). The Rust emulator executing the real stage 2 reaches the
application entry on a pinned shrunk image with the edited bytes read back. Tag [C] emulated, [I] silicon.

THE ZERO GAP BEFORE THE APPLICATION. In the Dell dump the zero run in front of the application is 5998 bytes (0x32112..0x33880); a read watch over all of it in the
Rust emulator through the boot and 3 application ticks gives 0 hits (watch on the partition table at 0x202000 does hit, so the
watch works). `prefix-zero-run` adds those bytes. `post-app-gap` is the zero gap between the application slot end and the first
partition (4 bytes): it is outside the boot CRC range but inside the trailer CRC range, and its sector may hold a refused
partition start (0x15e000 holds 0109 on the Dell), so it is last in the ledger and opt-in.

RANK. A window inside both CRC ranges (every prefix site) moves the boot word by d and the trailer word by C^D(d), a fixed linear map
of d (D = distance from the boot end to the trailer), however many such windows are used. So prefix sites alone restore two words only
when the edit itself moved them in that same relation, which an application edit does (everything it changes lies in the boot range)
and a partition-only edit does not (it moves the trailer word alone: that needs a trailer-only window, `post-app-gap`, or a
`partition-pad` window, which lies inside the edited partition). The solver reports a missing joint solution in that case.
"""

from __future__ import annotations

import hashlib
import itertools
from dataclasses import dataclass

from mstarfw import protected
from mstarfw.build import regions as reg
from mstarfw.codecs import deflate
from mstarfw.core import containers, trailer
from mstarfw.core.checksums import crc16_partition, crc32_boot
from mstarfw.core.errors import FormatError
from mstarfw.image import layout as layout_mod

MAX_COMBOS = 24
EXTRA_SITES = ("prefix-gap", "prefix-zero-run", "post-app-gap")


class PinError(FormatError):
    """The pin pass cannot be done (not opted in, layout differs from stock, or too few spare bytes)."""


@dataclass(frozen=True)
class Site:
    kind: str  # "app-slot-tail", "partition-pad", "prefix-gap", "prefix-zero-run", "post-app-gap"
    label: str
    start: int
    length: int
    tag: str

    @property
    def windows(self) -> list[tuple[int, int]]:
        wins = [(self.start + 4 * i, 4) for i in range(self.length // 4)]
        return wins[::-1] if self.kind == "prefix-zero-run" else wins  # nearest the application first (stable, deterministic)


@dataclass(frozen=True)
class PinResult:
    image: bytes
    ledger: tuple[Site, ...]
    used: tuple[tuple[int, int, str], ...]  # (site kind, offset, length) of the 4-byte windows written
    crc16_rewritten: tuple[int, ...]  # partition ids whose CRC-16 word was recomputed
    changed: tuple[tuple[int, int, str], ...]  # (offset, length, sha256_16 of the new bytes): everything that differs from the candidate
    statement: str


def keep_stock_tail(stock_blob: bytes, new_stream: bytes) -> bytes:
    """The stored blob after a shrinking edit: the new stream, then the STOCK bytes up to the end (never zeros)."""
    if len(new_stream) > len(stock_blob):
        raise PinError(f"new stream is {len(new_stream)} bytes, the stock slot {len(stock_blob)}")
    return new_stream + stock_blob[len(new_stream):]


def _used(blob: bytes) -> int:
    return deflate.inflate(blob)[1]


def ledger_of(candidate: bytes, stock: bytes, plan: reg.Plan, extra: tuple[str, ...] = ()) -> list[Site]:
    """Dead spare sites of a layout-preserving edit, in preference order (edited partitions, application, extras)."""
    sites: list[Site] = []
    for e in plan.entries:
        if e.ident in containers.OPAQUE_IDS or not e.compressed:
            continue
        a = e.address
        old, new = _used(stock[a:e.end]), _used(candidate[a:e.end])
        if new < old:
            sites.append(Site("partition-pad", f"partition {e.ident:04x} stream remainder", a + new, old - new, "[I]"))
    old, new = _used(stock[plan.app_start:plan.app_end]), _used(candidate[plan.app_start:plan.app_end])
    if new < old:
        sites.append(Site("app-slot-tail", "application stream remainder", plan.app_start + new, old - new, "[I]"))
    if "prefix-gap" in extra and "prefix-zero-run" not in extra:  # the zero run contains those 4 bytes
        at = plan.app_start - 4
        if not any(stock[at:plan.app_start]) and not any(candidate[at:plan.app_start]):
            sites.append(Site("prefix-gap", "last 4 bytes of the zero gap before the application", at, 4, "[I]"))
    if "prefix-zero-run" in extra:
        sites.append(_zero_run(candidate, stock, plan))
    if "post-app-gap" in extra and plan.gap >= 4:
        at, n = plan.app_end, plan.gap // 4 * 4
        if not any(stock[at:at + n]) and not any(candidate[at:at + n]):
            sites.append(Site("post-app-gap", "zero gap between the application slot and the first partition (trailer CRC only)", at, n, "[I]"))
    return [s for s in sites if s.length]


def _zero_run(candidate: bytes, stock: bytes, plan: reg.Plan) -> Site:
    """The zero run in front of the application stream, past the partition table, as whole 4-byte windows ([I]: no reader)."""
    count = int.from_bytes(stock[plan.table_at + 12:plan.table_at + 14], "big")
    floor = plan.table_at + 14 + 11 * count
    start = plan.app_start
    while start > floor and not stock[start - 1] and not candidate[start - 1]:
        start -= 1
    start += -start % 4  # whole windows only
    return Site("prefix-zero-run", "zero run in front of the application, past the partition table", start, (plan.app_start - start) // 4 * 4, "[I]")


def _solve(function, target: int, width: int) -> int | None:
    """x (width bits) with function(x) == target for a GF(2)-affine function, or None when no solution exists."""
    base = function(0)
    pivots: dict[int, tuple[int, int]] = {}

    def reduce(out: int, val: int) -> tuple[int, int]:
        while out and out.bit_length() in pivots:
            po, pv = pivots[out.bit_length()]
            out, val = out ^ po, val ^ pv
        return out, val

    for bit in range(width):
        out, val = reduce(function(1 << bit) ^ base, 1 << bit)
        if out:
            pivots[out.bit_length()] = (out, val)
    rest, x = reduce(target ^ base, 0)
    return None if rest else x


def _words(stock: bytes, plan: reg.Plan) -> tuple[int, int, int, int]:
    """(boot crc, boot end, trailer crc, trailer position) as stored in stock."""
    d = plan.descriptor_at
    boot_crc = int.from_bytes(stock[d + 20:d + 24], "little")
    boot_end = int.from_bytes(stock[d + 12:d + 16], "little")
    t = plan.trailer_at
    return boot_crc, boot_end, int.from_bytes(stock[t:t + 4], "big"), t


def pin(candidate: bytes, stock: bytes, *, opt_in: bool = False, extra_sites: tuple[str, ...] = (), approvals=(),
        catalogue: dict[str, dict] | None = None) -> PinResult:
    """Pin the stored boot and trailer CRC-32 words of `stock` onto the edited `candidate` (same size, same layout)."""
    if opt_in is not True:
        raise PinError("the pin pass is an explicit opt-in: pass opt_in=True (it keeps stock CRC words by writing spare bytes)")
    bad = [s for s in extra_sites if s not in EXTRA_SITES]
    if bad:
        raise PinError(f"unknown extra site {bad[0]!r}; known: {', '.join(EXTRA_SITES)}")
    if len(candidate) != len(stock):
        raise PinError(f"candidate is {len(candidate)} bytes, stock {len(stock)}: the pin pass needs the keep-layout form")
    protected.enforce(stock, candidate, approvals=approvals, catalogue=catalogue)  # the candidate's edit; hdcp never, dangerous with a catalogue approval
    plan = reg.plan_of(stock)
    rows = lambda img: tuple((e.ident, e.address, e.length) for e in layout_mod.scan(img).entries)  # noqa: E731  (stored table rows)
    if rows(candidate) != rows(stock) \
            or candidate[plan.descriptor_at:plan.descriptor_at + 40] != stock[plan.descriptor_at:plan.descriptor_at + 40] \
            or candidate[plan.trailer_at:plan.trailer_at + 4] != stock[plan.trailer_at:plan.trailer_at + 4]:
        raise PinError("candidate layout, descriptor or stored trailer word differs from stock: not a keep-layout edit")
    if trailer.unused(stock, plan.trailer_at) or trailer.whole_file(stock, plan.trailer_at, layout_mod.scan(stock).quirks) is not None:
        raise PinError("this file does not use the trailer CRC-32 or has a CRC-32 of the whole file: the pin pass is made for the Dell UP2718Q's two words")
    boot_crc, boot_end, trailer_crc, trailer_at = _words(stock, plan)
    boot_range = (plan.prefix, boot_end)
    sealed = [r for r in reg.regions_of(stock, plan) if r.kind != reg.PAYLOAD]

    def crcs(buf) -> tuple[int, int]:
        return crc32_boot(bytes(buf[boot_range[0]:boot_range[1]])), crc32_boot(bytes(buf[:trailer_at]))

    # The partitions this pass may recompute a CRC-16 for: compressed, not opaque, and different from stock.
    edited = [e for e in plan.entries if e.compressed and e.ident not in containers.OPAQUE_IDS and candidate[e.address:e.end] != stock[e.address:e.end]]

    def fix16(buf, parts) -> None:
        for e in parts:
            buf[e.end - 2:e.end] = crc16_partition(bytes(buf[e.address:e.end - 2])).to_bytes(2, "big")

    work = bytearray(candidate)
    fix16(work, edited)
    now = crcs(work)
    stale = [i for i, (a, b) in enumerate(zip(now, (boot_crc, trailer_crc))) if a != b]
    ledger = ledger_of(candidate, stock, plan, extra_sites)
    for s in ledger:
        hit = [r.id for r in sealed if r.start < s.start + s.length and s.start < r.end]
        if hit:
            raise PinError(f"site {s.kind} at {s.start:#x} overlaps a non-payload region ({hit[0]}): refused")
    wins = [(s.kind, a, n) for s in ledger for a, n in s.windows]
    free = 4 * len(wins)
    if not stale:
        return _result(bytes(work), candidate, ledger, (), edited, "both CRC-32 words already equal stock; no spare byte written")
    need = 4 * len(stale)
    if free < need:
        have = ", ".join(f"{s.kind} {s.start:#x}+{s.length}" for s in ledger) or "none"
        raise PinError(f"pin needs {need} free bytes ({len(stale)} CRC-32 word(s) to restore, 4 bytes each) and the ledger has {free} "
                       f"(sites: {have}): short by {need - free} byte(s); an edit must shrink its stream by at least {need - free} more byte(s)")
    for combo in itertools.islice(itertools.combinations(wins, len(stale)), MAX_COMBOS):
        hosts = [e for e in edited if any(e.address <= a < e.end for _, a, _ in combo)]

        def function(x: int, combo=combo, hosts=hosts) -> int:
            for i, (_, a, _) in enumerate(combo):
                work[a:a + 4] = ((x >> (32 * i)) & 0xFFFFFFFF).to_bytes(4, "little")
            fix16(work, hosts)
            boot, trailer = crcs(work)
            return boot << 32 | trailer

        x = _solve(function, boot_crc << 32 | trailer_crc, 32 * len(combo))
        if x is not None and function(x) == boot_crc << 32 | trailer_crc:
            return _result(bytes(work), candidate, ledger, combo, edited, "")
    raise PinError(f"pin: no joint solution among the first {MAX_COMBOS} spare-window combinations (ledger has {free} bytes; windows inside both CRC ranges, "
                   "such as the prefix sites, change the two words in a fixed relation and cannot restore a trailer-only change: name post-app-gap)")


def _result(image: bytes, candidate: bytes, ledger, used, edited, note: str) -> PinResult:
    diffs, i = [], 0
    while i < len(image):
        if image[i] == candidate[i]:
            i += 1
            continue
        j = i
        while j < len(image) and image[j] != candidate[j]:
            j += 1
        diffs.append((i, j - i, hashlib.sha256(image[i:j]).hexdigest()[:16]))
        i = j
    where = "; ".join(f"{n} bytes at {o:#x}" for o, n, _ in diffs) or "nothing"
    text = (f"pin pass (opt-in): {note or 'wrote ' + str(4 * len(used)) + ' spare bytes in ' + ', '.join(sorted({k for k, _, _ in used}))}; "
            f"bytes that differ from the candidate: {where}. Recomputed CRC-16 of partition(s): "
            f"{', '.join(f'{e.ident:04x}' for e in edited) or 'none'}. Boot and trailer CRC-32 words are the stock words, left as stored. "
            "Untouched: boot area, descriptor, trailer text and signature, Secure R2, key partitions. "
            "No signature was recomputed or made valid: a signature covering changed bytes is stale.")
    return PinResult(image, tuple(ledger), tuple(used), tuple(e.ident for e in edited), tuple(diffs), text)


__all__ = ["PinError", "PinResult", "Site", "keep_stock_tail", "ledger_of", "pin"]
