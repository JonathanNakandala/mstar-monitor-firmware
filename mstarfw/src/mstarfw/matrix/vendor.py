"""DDC/CI vendor sub-command tables across firmwares, found by their jump-table signature (bytes only, no disassembly).

Facts (code reading of the disassembly of the KTC, GP27U, Dough and Dell applications):

* [C] The DDC/CI request handler dispatches on the opcode byte (`buf[1]`): 0x01 Get VCP, 0x03 Set VCP, 0x07 table read,
  0xC6/0xC8 (MStar service reads/writes), 0xF3 capabilities and the vendor opcodes **0xCC, 0xF0 and 0xF1**. In the KTC image
  (listing 0x274f08) 0xCC, 0xF0 and 0xF1 all branch to one router (0x277aa6), which hands the sub-command byte `buf[2]` to a
  jump-table switch (0x276d95): `jump[(sub - 0x30) & 0xFF]`, 208 slots, **39 sub-commands** 0x30, 0x31, 0x34-0x38, 0x3A-0x3C,
  0x3E, 0x3F, 0x8D-0x90, 0xA7-0xA9, 0xAC, 0xD0-0xD3, 0xF0-0xFB, 0xFD-0xFF. The Dough image has the identical table, and the
  GP27U image has it after a 29-slot table of its own (sub-commands below 0x1D, a second vendor family).
* [C] The Dell application dispatches F0 and F1 differently: `dell_cal_subcode_dispatch` (listing 0x20c0be) indexes a 236-slot table
  by the sub-code directly and has 92 handlers (0x02 0x04 0x08 0x10 0x12 ... 0xFF); its F0 writes and F1 reads.
  Which of the 39 MStar sub-commands the Dell also carries is the intersection
  printed by `compare_subcodes` (the Dell's table is its own set, not the MStar one) [I].

What this module does: find the sub-command jump tables of an application from its bytes, so the question "does this firmware
have vendor sub-command handlers, and which table is it" is answered without a disassembler.
"""

from __future__ import annotations

import struct
from array import array
from collections import Counter
from dataclasses import dataclass

from mstarfw.core.containers import DEFAULT_APP_BASE

BASE = DEFAULT_APP_BASE  # a caller with a file gives the file's own

# Relative slot numbers (sub-command minus 0x30) of the 39 non-default slots of the MStar vendor table (KTC 0x33C198).
MSTAR_VENDOR_SLOTS = (0, 1, 4, 5, 6, 7, 8, 10, 11, 12, 14, 15, 93, 94, 95, 96, 119, 120, 121, 124, 160, 161, 162, 163, 192, 193,
                      194, 195, 196, 197, 198, 199, 200, 201, 202, 203, 205, 206, 207)
MSTAR_VENDOR_SUBCODES = tuple(0x30 + s for s in MSTAR_VENDOR_SLOTS)

# Sub-codes with a handler in the Dell table `dell_cal_subcode_dispatch` (slot = sub-code; slots 176..235 are all handlers).
DELL_VENDOR_SUBCODES = (0x02, 0x04, 0x08, 0x10, 0x12, 0x14, 0x16, 0x17, 0x18, 0x30, 0x31, 0x32, 0x34, 0x35, 0x36, 0x37, 0x40, 0x44,
                        0x50, 0x70, 0x71, 0x72, 0x73, 0x74, 0x75, 0x79, 0x7A, 0x7B, 0x8A, 0x90, 0x9A, 0x9B, 0x9C, *range(0xB0, 0xEC))


@dataclass(frozen=True)
class JumpTable:
    at: int  # application offset
    length: int
    default: int  # the most common target (the "no handler" slot)
    non_default: tuple[int, ...]  # slot numbers whose target is not the default
    base: int = BASE  # run-time address of application offset 0

    @property
    def address(self) -> int:
        return self.at + self.base


def find_jump_tables(app: bytes, base: int = BASE, span: int | None = None, min_len: int = 40, min_default: int = 10) -> list[JumpTable]:
    """Runs of at least `min_len` aligned u32 values that all point into the code area (`base`..`base+span`, default the whole
    application) and in which one target dominates (the default of a switch)."""
    n = len(app) // 4
    span = span if span is not None else len(app)
    words = array("I")
    words.frombytes(app[: 4 * n])
    if struct.pack("=I", 1) != struct.pack("<I", 1):  # pragma: no cover (big-endian host)
        words.byteswap()
    out: list[JumpTable] = []
    i = 0
    while i < n:
        if not base <= words[i] < base + span:
            i += 1
            continue
        j = i
        while j < n and base <= words[j] < base + span:
            j += 1
        if j - i >= min_len:
            seg = list(words[i:j])
            (default, count), = Counter(seg).most_common(1)
            if count >= min_default and count >= len(seg) // 4:
                out.append(JumpTable(4 * i, len(seg), default, tuple(k for k, v in enumerate(seg) if v != default), base))
        i = j
    return out


def match_slots(table: JumpTable, slots: tuple[int, ...], min_hits: int | None = None, extra: int = 2) -> int | None:
    """The shift `s` such that slot `p + s` has a handler for at least `min_hits` of the wanted slots `p` (all by default)
    and at most `extra` further handlers lie inside the window `s .. s + max(slots)`; None when no shift fits. The window
    test keeps a merged run of several tables from matching by accident."""
    need = len(slots) if min_hits is None else min_hits
    have = sorted(table.non_default)
    span = max(slots) + 1
    best = None
    hs = set(have)
    for s in range(table.length):  # the window may run past the end of the table (the LG variant is shorter)
        hits = sum(p + s in hs for p in slots)
        if hits < need:
            continue
        inside = sum(s <= h < s + span for h in have)
        if inside - hits <= extra and (best is None or hits > best[0]):
            best = (hits, s)
    return None if best is None else best[1]


def vendor_report(app: bytes, base: int = BASE) -> dict:
    """{tables, mstar, dell}: the jump tables found, where the MStar vendor sub-command table is (the best table that has at
    least 28 of the 39 reference slots with at most 8 extra handlers inside the window, so the LG's 35-sub-command variant is
    found too), and where the Dell's `dell_cal_subcode_dispatch` table is. `subcodes` is the list of sub-commands with a handler
    in the window, taking slot `first_slot` to be sub-command 0x30."""
    tables = find_jump_tables(app, base)
    res: dict = {"tables": len(tables), "mstar": None, "dell": None}
    best = None
    for t in tables:
        s = match_slots(t, MSTAR_VENDOR_SLOTS, min_hits=24, extra=8)
        if s is not None:
            hits = sum(p + s in set(t.non_default) for p in MSTAR_VENDOR_SLOTS)
            if best is None or hits > best[0]:
                best = (hits, t, s)
        d = match_slots(t, DELL_VENDOR_SUBCODES, min_hits=len(DELL_VENDOR_SUBCODES) * 9 // 10)
        if d is not None and res["dell"] is None:
            res["dell"] = {"table_at": t.address, "length": t.length, "handlers": len(t.non_default)}
    if best:
        hits, t, s = best
        span = max(MSTAR_VENDOR_SLOTS) + 1
        subs = sorted(0x30 + (h - s) for h in t.non_default if s <= h < s + span)
        res["mstar"] = {"table_at": t.address, "length": t.length, "first_slot": s, "reference_hits": hits,
                        "subcodes": subs, "handlers": len(subs)}
    return res


def compare_subcodes() -> dict:
    """The MStar and Dell vendor sub-command sets, their overlap and what only each has."""
    m, d = set(MSTAR_VENDOR_SUBCODES), set(DELL_VENDOR_SUBCODES)
    return {"mstar": sorted(m), "dell": sorted(d), "both": sorted(m & d), "only_mstar": sorted(m - d), "only_dell": sorted(d - m)}
