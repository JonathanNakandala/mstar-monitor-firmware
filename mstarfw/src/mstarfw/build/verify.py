"""Offline verifier suite for a built image: independent checks, one machine-readable report.

INDEPENDENCE. Nothing here imports the builder or the model the builder uses (`mstarfw.build.fields|regions|assemble|
manifest|pin|sealed`, `mstarfw.core.containers|checksums`, `mstarfw.codecs`, `mstarfw.image.*`). The image is parsed by
code in this file (struct, zlib, hashlib only), both CRCs are computed here (table driven, cross-checked by a second
formulation), and the field-table expressions are evaluated by an evaluator written here. Only DATA is shared: the
field table, the layout policy and the trust-map JSON under `mstarfw/data/` (read as JSON files). A bug in the builder's
computation therefore shows up as a disagreement instead of being reproduced.

OUTCOMES. Every check ends `pass`, `fail`, `warn` or `skip` (with the reason); `skip` is never `pass`. The report lists
which ran and which were skipped. Deterministic: no clock, sorted keys, a self-hash over the content.

SAFETY. Offsets, lengths, counts and 16-hex sha256 prefixes only: sealed bytes (boot area, Secure R2 0109, key
partitions 0817/0827, trailer text and signature) are hashed in memory and never kept or printed. Nothing here signs,
recomputes, strips or forges a signature: the tail is compared with the stock tail and labelled `carried` or `stale`.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import struct
import sys
import zlib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Callable

SCHEMA = "mstarfw.verify-report/1"
VERIFIER_VERSION = 1
PASS, FAIL, WARN, SKIP = "pass", "fail", "warn", "skip"
DEFAULT_FAMILY = "dell-up2718q"
WHOLE_FILE_FAMILY = "dell-up3218k"  # the field table for files with a CRC-32 of the whole file

TABLE_MAGIC = bytes.fromhex("54454c0958336900")
PREFIX_LEN, TABLE_IN_PREFIX, LOAD_ADDR = 0x3800, 0x2000, 0x200000
FLAG_COMPRESSED = 4
UNSET = 0xCCCCCCCC  # an address or length that was never filled in
SEALED_IDS = (0x0109, 0x0817, 0x0827)  # Secure R2 and the two key partitions: carried, never decoded
OPAQUE_IDS = SEALED_IDS + (0xD000,)
DESCRIPTOR_SPAN = 0x80
HP_SIG, HP_BLOCK = 256, 786
DELL_HEX = 264
SECTOR = 0x1000

_HEX = rb"[0-9A-Fa-f]"
_DELL_SIG = re.compile(rb"(?<!" + _HEX + rb")" + _HEX + rb"{%d}(?!" % DELL_HEX + _HEX + rb")")


def _h16(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


# ---------------------------------------------------------------- checksums (own implementations)

def _t32() -> list[int]:
    out = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7 if c & 0x80000000 else c << 1) & 0xFFFFFFFF
        out.append(c)
    return out


def _t16() -> list[int]:
    out = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x8005 if c & 0x8000 else c << 1) & 0xFFFF
        out.append(c)
    return out


_T32, _T16 = _t32(), _t16()
_REV = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def crc32_msb(data: bytes) -> int:
    """CRC-32 poly 04C11DB7, seed 0, MSB first, no reflection, no final xor (table driven)."""
    c = 0
    for b in data:
        c = ((c << 8) & 0xFFFFFFFF) ^ _T32[(c >> 24) ^ b]
    return c


def crc32_via_zlib(data: bytes) -> int:
    """The same CRC through zlib's reflected CRC-32 (bit-reverse the input and the result): a second formulation."""
    r = zlib.crc32(bytes(data).translate(_REV), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int.from_bytes(r.to_bytes(4, "little").translate(_REV), "big")


def crc16_msb(data: bytes) -> int:
    """CRC-16 poly 8005, seed 0, MSB first (table driven)."""
    c = 0
    for b in data:
        c = ((c << 8) & 0xFFFF) ^ _T16[(c >> 8) ^ b]
    return c


def crc16_bitwise(data: bytes) -> int:
    """The same CRC-16 bit by bit (no table): a second formulation, used on inputs up to BITWISE_LIMIT bytes."""
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x8005 if c & 0x8000 else c << 1) & 0xFFFF
    return c


BITWISE_LIMIT = 1 << 16


# ---------------------------------------------------------------- the image, parsed here

@dataclass
class Ent:
    index: int
    ident: int
    addr: int
    length: int
    flags: int
    planned: int = 0

    @property
    def end(self) -> int:
        return self.addr + self.length

    @property
    def compressed(self) -> bool:
        return bool(self.flags & FLAG_COMPRESSED)


@dataclass
class Img:
    data: bytes
    problems: list[str] = field(default_factory=list)
    table_at: int | None = None
    prefix: int | None = None
    desc_at: int | None = None
    desc: tuple[int, ...] | None = None
    ents: list[Ent] = field(default_factory=list)
    app_start: int | None = None
    app_end: int | None = None  # end of the application SLOT (see parse): the stream plus its 6-byte tail, or the descriptor end when the stream is shorter
    app_slack: int = 0  # dead bytes between the end of the stream and the size word at the slot end (a shrunk, kept-layout application)
    app_inflated: int | None = None
    trailer_at: int | None = None  # end of the last partition as the table places them
    rows: list[Ent] = field(default_factory=list)  # every table row, those that hold no partition included
    whole_at: int | None = None  # where a CRC-32 of the whole file is stored (`_whole_file`); None when the file has none

    @property
    def usable(self) -> bool:
        return None not in (self.table_at, self.prefix, self.desc_at, self.app_end, self.trailer_at) and bool(self.ents)

    def symbols(self) -> dict[str, int]:
        return {"size": len(self.data), "prefix": self.prefix, "descriptor_at": self.desc_at, "table_at": self.table_at,
                "load_base": self.desc[1], "app_start": self.app_start, "app_end": self.app_end, "app_inflated": self.app_inflated,
                "trailer_at": self.trailer_at}


def _inflate(blob: bytes) -> tuple[bytes, int] | None:
    """(content, bytes consumed) of one raw DEFLATE stream at the start of `blob`, or None when it is not a complete stream."""
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(blob)
    except zlib.error:
        return None
    return (out, len(blob) - len(d.unused_data)) if d.eof else None


def parse(data: bytes) -> Img:
    im = Img(data)
    p = im.problems
    t = data.find(TABLE_MAGIC)
    if t < 0 or t < TABLE_IN_PREFIX:
        p.append("partition table magic not found or misplaced")
        return im
    im.table_at, im.prefix = t, t - TABLE_IN_PREFIX
    pat, at = struct.pack("<II", im.prefix, LOAD_ADDR), 0
    while True:
        at = data.find(pat, at, im.prefix)
        if at < 0:
            p.append("image descriptor not found")
            return im
        if at % 4 == 0:
            break
        at += 1
    im.desc_at = at
    im.desc = struct.unpack_from("<12I", data, at)
    count = struct.unpack_from(">H", data, t + 12)[0]
    cap = (PREFIX_LEN - TABLE_IN_PREFIX - 14) // 11
    if not 0 < count <= cap or t + 14 + 11 * count > len(data):
        p.append(f"partition count {count} is outside 1..{cap}")
        return im
    for i in range(count):
        ident, addr, length, flags = struct.unpack_from(">HIIB", data, t + 14 + 11 * i)
        im.rows.append(Ent(i, ident, addr, length, flags))
    im.ents = [e for e in im.rows if e.length != UNSET]  # a row without a length is unused, or its partition lies behind the image (`Img.rows`)
    if not im.ents:
        p.append("no partition in the table")
        return im
    im.app_start = im.prefix + PREFIX_LEN
    # The stream is inflated without trusting the stored descriptor end (a damaged end word is V01's finding, not a reason to stop).
    got = _inflate(data[im.app_start:])
    if got is None:
        p.append("application stream is not a complete DEFLATE stream")
        return im
    im.app_inflated, im.app_end = len(got[0]), im.app_start + got[1] + 6
    # KEPT SLOT LAYOUT. Stage 2 does not find the application end from the stream: it takes the image length from the
    # word at prefix+0x114a (listing 0x5403..0x5407), passes length-6 as the source length (0x5448) and reads the inflated-size word
    # from the SLOT END (0x540a..0x5437), then calls the inflater (0x5450), whose result it ignores (0x5454). It stops at the final
    # DEFLATE block, so bytes between a shorter stream and the size word are never read. A descriptor end (+0xc) beyond the stream
    # whose slot end carries the right size word is therefore the same image, not a damaged one; the stream-derived end stays the
    # fallback so that a wrong end word is still found by V01.
    end = im.desc[3]
    if end > im.app_end and end <= len(data) and struct.unpack_from("<I", data, end - 6)[0] == im.app_inflated:
        im.app_slack, im.app_end = end - im.app_end, end
    order = sorted(im.ents, key=lambda e: e.addr)
    pos = order[0].addr
    for e in order:
        e.planned, pos = pos, pos + e.length
    im.trailer_at = pos
    im.whole_at = _whole_file(im)
    return im


def _own_length_end(data: bytes, e: Ent) -> int | None:
    """End of a partition whose length is in a 16-byte header in front of it (u32 big endian, magic 12 34 56 78 last), or None."""
    head = data[e.addr:e.addr + 16]
    return e.addr + 16 + int.from_bytes(head[:4], "big") if len(head) == 16 and head[12:] == bytes.fromhex("12345678") else None


def _whole_file(im: Img) -> int | None:
    """Where the CRC-32 of the whole file is stored. Dell UP3218K files: the trailer CRC-32 field is zero, and the last four bytes
    fit the rest, or a partition with its own length ends right in front of them."""
    at, t = len(im.data) - 4, im.trailer_at
    if at < t + 4 or im.data[t:t + 4] != bytes(4):
        return None
    ends = {_own_length_end(im.data, e) for e in im.rows if e.length == UNSET and e.addr != UNSET}
    return at if at in ends or crc32_via_zlib(im.data[:at]) == int.from_bytes(im.data[at:], "big") != 0 else None


# ---------------------------------------------------------------- the field table (shared data), evaluated here

def _json(rel: str) -> dict:
    return json.loads(resources.files("mstarfw").joinpath(rel).read_text(encoding="utf-8"))


def _expr(text: str, sym: dict[str, int]) -> int:
    """Names from `sym`, integer literals, + - * and parentheses: nothing else is accepted."""
    def go(n: ast.AST) -> int:
        if isinstance(n, ast.Expression):
            return go(n.body)
        if isinstance(n, ast.Constant) and type(n.value) is int:
            return n.value
        if isinstance(n, ast.Name) and n.id in sym:
            return sym[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -go(n.operand)
        if isinstance(n, ast.BinOp):
            l, r = go(n.left), go(n.right)
            if isinstance(n.op, ast.Add):
                return l + r
            if isinstance(n.op, ast.Sub):
                return l - r
            if isinstance(n.op, ast.Mult):
                return l * r
        raise ValueError(f"unsupported expression element in {text!r}")
    return go(ast.parse(text, mode="eval"))


@dataclass
class Fld:
    id: str
    spec: str
    offset: int
    width: int
    stored: int
    computed: int
    algorithm: str
    inputs: tuple[tuple[int, int], ...]
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and self.stored == self.computed


def _has(rel: str) -> bool:
    return resources.files("mstarfw").joinpath(rel).is_file()


def evaluate_fields(im: Img, family: str | None = None) -> list[Fld]:
    """`family` names a field table; without one of its own (or without a name) the layout of the image decides."""
    if family is None or not _has(f"data/fieldtables/{family}.json"):
        family = WHOLE_FILE_FAMILY if im.whole_at is not None else DEFAULT_FAMILY
    table = _json(f"data/fieldtables/{family}.json")
    base = im.symbols()
    data = im.data
    out: list[Fld] = []
    for f in table["fields"]:
        each = f.get("each", "")
        if not each:
            insts = [(f["id"], base)]
        else:
            if each == "table":
                sel = list(im.ents)
            elif each == "crc16":
                sel = [e for e in im.ents if e.compressed and e.ident not in OPAQUE_IDS]
            elif each == "d000":
                sel = [e for e in im.ents if e.ident == 0xD000]
            else:
                raise ValueError(f"unknown each rule {each!r}")
            insts = [(f"{f['id']}:{e.ident:04x}", {**base, "part_addr": e.planned, "part_len": e.length, "part_index": e.index}) for e in sel]
        big, w = f["endian"] == "be", f["width"]
        for iid, sym in insts:
            off = _expr(f["location"], sym)
            if off < 0 or off + w > len(data):
                out.append(Fld(iid, f["id"], off, w, 0, 0, f["algorithm"], (), "location outside the image"))
                continue
            stored = int.from_bytes(data[off:off + w], "big" if big else "little")
            ranges = tuple((_expr(a, sym), _expr(b, sym)) for a, b in f.get("inputs", []))
            algo, err = f["algorithm"], ""
            if algo == "u32-expr":
                val = _expr(f["expr"], sym) & 0xFFFFFFFF
            elif any(a < 0 or b > len(data) or a > b for a, b in ranges):
                val, err = 0, "input range outside the image"
            else:
                blob = b"".join(data[a:b] for a, b in ranges)
                val = crc16_msb(blob) if algo == "crc16-0x8005" else crc32_msb(blob)
            out.append(Fld(iid, f["id"], off, w, stored, val, algo, ranges, err))
    return out


# ---------------------------------------------------------------- results

@dataclass
class Check:
    id: str
    title: str
    status: str
    summary: str
    evidence: dict = field(default_factory=dict)
    tag: str = "[C]"

    def as_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "status": self.status, "summary": self.summary, "evidence": self.evidence, "tag": self.tag}


def _skip(cid: str, title: str, why: str) -> Check:
    return Check(cid, title, SKIP, why, {"reason": why})


def _runs(offsets: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for o in sorted(offsets):
        if out and o == out[-1][1]:
            out[-1][1] += 1
        else:
            out.append([o, o + 1])
    return out


def _changed(a: bytes, b: bytes) -> list[int]:
    """Offsets where two equal-length images differ (scans only the sectors that differ)."""
    out: list[int] = []
    for s in range(0, len(a), SECTOR):
        x, y = a[s:s + SECTOR], b[s:s + SECTOR]
        if x != y:
            out += [s + i for i in range(len(x)) if x[i] != y[i]]
    return out


# ---------------------------------------------------------------- checks

def v01_structure(im: Img, stock_im: Img | None) -> Check:
    title = "partition table and descriptor sanity"
    if not im.usable:
        return Check("V01-structure", title, FAIL, "; ".join(im.problems) or "unusable image", {"problems": im.problems})
    bad: list[str] = []
    warn: list[str] = []
    size, d = len(im.data), im.desc
    if d[0] != im.prefix:
        bad.append(f"descriptor word 0 is {d[0]:#x}, the prefix is {im.prefix:#x}")
    if d[3] != im.app_end:
        bad.append(f"descriptor end {d[3]:#x} differs from the application end {im.app_end:#x} derived from the stream")
    if d[8] != im.trailer_at:
        bad.append(f"descriptor trailer position {d[8]:#x} differs from the end of the last partition {im.trailer_at:#x}")
    if d[9] != im.desc_at:
        warn.append(f"descriptor word 9 is {d[9]:#x}, the descriptor is at {im.desc_at:#x}")
    tail = struct.unpack_from("<I", im.data, im.app_end - 6)[0]
    if tail != im.app_inflated:
        bad.append(f"application tail size {tail:#x} differs from the inflated length {im.app_inflated:#x}")
    ids = [e.ident for e in im.ents]
    for i in sorted({i for i in ids if ids.count(i) > 1}):
        bad.append(f"duplicate partition id {i:04x}")
    order = sorted(im.ents, key=lambda e: e.addr)
    if order[0].addr < im.app_end:
        bad.append(f"first partition at {order[0].addr:#x} lies inside the application (ends {im.app_end:#x})")
    for a, b in zip(order, order[1:]):
        if a.end != b.addr:
            bad.append(f"partitions {a.ident:04x} and {b.ident:04x} are not packed: end {a.end:#x}, next {b.addr:#x}")
    for e in order:
        if e.length <= 0 or e.end > size:
            bad.append(f"partition {e.ident:04x} [{e.addr:#x}, {e.end:#x}) does not fit the image")
        if e.flags not in (0, FLAG_COMPRESSED):
            warn.append(f"partition {e.ident:04x} has unusual flags {e.flags:#x}")
    if im.trailer_at + 4 > size:
        bad.append("trailer CRC lies outside the image")
    if 0x0109 not in ids:
        warn.append("no Secure R2 partition 0109")
    if order[-1].ident != 0xD000:
        warn.append("last partition is not the d000 end marker")
    checked = slack = 0
    for e in im.ents:
        if not e.compressed or e.ident in OPAQUE_IDS or e.end > size or e.length < 8:
            continue
        raw = im.data[e.addr:e.end]
        got = _inflate(raw)
        checked += 1
        if got is None:
            bad.append(f"partition {e.ident:04x}: not a complete DEFLATE stream")
            continue
        tl = raw[got[1]:]
        if len(tl) < 8 or struct.unpack_from("<I", tl)[0] != len(got[0]) or tl[4:6] != b"\xbe\xef":
            # A shrunk, kept-layout partition: the stock tail stays at the end of the stored blob and dead bytes follow the stream
            # (the loader searches the last 12 bytes for the marker: partition_load 0x29e281).
            # Tail form: u32 size, BE EF, zero pad, CRC-16 (the last two bytes); the marker lies in the last 12 bytes.
            m = next((m for m in range(max(got[1] + 4, len(raw) - 12), len(raw) - 1)
                      if raw[m:m + 2] == b"\xbe\xef" and struct.unpack_from("<I", raw, m - 4)[0] == len(got[0]) and not any(raw[m + 2:-2])), None)
            if m is not None:
                slack += m - 4 - got[1]
            else:
                bad.append(f"partition {e.ident:04x}: stream tail (size, BE EF) is wrong")
    ev = {"partitions": len(im.ents), "compressed_checked": checked, "prefix": im.prefix, "descriptor_at": im.desc_at, "table_at": im.table_at,
          "app_end": im.app_end, "trailer_at": im.trailer_at, "second_slot_word": d[6]}
    if im.app_slack or slack:  # only for a kept-layout shrunk image, so reports of ordinary images keep their bytes (goldens, attestations)
        ev["application_dead_bytes_before_tail"], ev["partition_dead_bytes_before_tail"] = im.app_slack, slack
    if stock_im is not None and stock_im.usable:
        gap, sgap = order[0].addr - im.app_end, sorted(stock_im.ents, key=lambda e: e.addr)[0].addr - stock_im.app_end
        ev["gap"], ev["stock_gap"] = gap, sgap
        if gap != sgap:
            warn.append(f"the gap behind the application is {gap:#x}, stock has {sgap:#x}")
        bad += _changed_rows(im, stock_im)
        if [e.ident for e in order] != [e.ident for e in sorted(stock_im.ents, key=lambda e: e.addr)]:
            warn.append("partition order differs from stock")
    ev["problems"], ev["warnings"] = bad, warn
    if bad:
        return Check("V01-structure", title, FAIL, f"{len(bad)} structural problem(s): {bad[0]}", ev)
    if warn:
        return Check("V01-structure", title, WARN, f"{len(warn)} warning(s): {warn[0]}", ev)
    note = f"; kept slot layout: {im.app_slack} dead byte(s) between the application stream and its tail, {slack} in partition blobs [I: the inflater stops at the final block]" if im.app_slack or slack else ""
    return Check("V01-structure", title, PASS, f"{len(im.ents)} partitions packed, descriptor words consistent{note}", ev)


def _changed_rows(im: Img, stock_im: Img) -> list[str]:
    """Table rows that no edit may change: their number, their ids and flags, and every row that holds no packed partition."""
    if len(im.rows) != len(stock_im.rows):
        return [f"the partition table has {len(im.rows)} rows, stock has {len(stock_im.rows)}"]
    bad = []
    for a, b in zip(im.rows, stock_im.rows):
        packed = a.length != UNSET and b.length != UNSET
        if (a.ident, a.flags) != (b.ident, b.flags) or not packed and (a.addr, a.length) != (b.addr, b.length):
            bad.append(f"table row {a.index} (id {b.ident:04x} in stock) differs from stock, though no edit changes such a row")
    return bad


def v02_fields(im: Img, family: str) -> tuple[Check, list[Fld]]:
    title = "every checked CRC/sum field is consistent (own recomputation per the field table)"
    if not im.usable:
        return _skip("V02-fields", title, "image structure unusable (see V01)"), []
    flds = evaluate_fields(im, family)
    stale = [f for f in flds if not f.ok]
    by_algo: dict[str, int] = {}
    for f in flds:
        by_algo[f.algorithm] = by_algo.get(f.algorithm, 0) + 1
    ev = {"fields": len(flds), "by_algorithm": by_algo,
          "stale": [{"field": f.id, "offset": f.offset, "stored": f"{f.stored:0{2 * f.width}x}", "computed": f"{f.computed:0{2 * f.width}x}", "error": f.error} for f in stale]}
    if stale:
        return Check("V02-fields", title, FAIL, f"{len(stale)} of {len(flds)} fields stale: {stale[0].id} at {stale[0].offset:#x}", ev), flds
    return Check("V02-fields", title, PASS, f"all {len(flds)} fields agree", ev), flds


def v03_crc_cross(im: Img, flds: list[Fld]) -> Check:
    title = "second CRC formulation agrees with the first on every CRC field"
    if not flds:
        return _skip("V03-crc-cross", title, "no field list (see V01/V02)")
    n32 = n16 = skipped = 0
    bad: list[str] = []
    for f in flds:
        if f.algorithm == "u32-expr" or f.error:
            continue
        blob = b"".join(im.data[a:b] for a, b in f.inputs)
        if f.algorithm.startswith("crc32"):
            n32 += 1
            if crc32_via_zlib(blob) != f.computed:
                bad.append(f"{f.id}: table {f.computed:#x}, zlib form {crc32_via_zlib(blob):#x}")
        elif len(blob) <= BITWISE_LIMIT:
            n16 += 1
            if crc16_bitwise(blob) != f.computed:
                bad.append(f"{f.id}: table {f.computed:#x}, bitwise {crc16_bitwise(blob):#x}")
        else:
            skipped += 1
    ev = {"crc32_cross_checked": n32, "crc16_cross_checked": n16, "crc16_over_limit_not_cross_checked": skipped, "disagreements": bad}
    if bad:
        return Check("V03-crc-cross", title, FAIL, bad[0], ev)
    return Check("V03-crc-cross", title, PASS, f"{n32} CRC-32 and {n16} CRC-16 inputs agree across formulations", ev)


def _policy(family: str) -> dict:
    return _json(f"data/layout_policy/{family}.json")


def v04_policy(im: Img, stock: bytes | None, family: str, target: str) -> Check:
    title = "layout-policy refuse ranges unchanged against stock"
    if stock is None:
        return _skip("V04-refuse-ranges", title, "no stock image supplied to compare against")
    if not _has(f"data/layout_policy/{family}.json"):
        return _skip("V04-refuse-ranges", title, f"no write policy for {family}: such a file is for the emulator only")
    pol = _policy(family)
    rows, bad = [], []
    for r in pol["refuse"]:
        a, b = int(r["start"], 16), int(r["end"], 16)
        b = min(b, len(stock), len(im.data))  # a range past the end of a short (synthetic) image is clipped
        sa, sb = stock[a:b], im.data[a:b]
        same = sa == sb
        n = 0 if same else (sum(1 for x, y in zip(sa, sb) if x != y) + abs(len(sa) - len(sb)))
        rows.append({"label": r["label"], "start": a, "end": b, "stock_sha256_16": _h16(sa), "image_sha256_16": _h16(sb), "equal": same, "changed_bytes": n})
        if not same:
            bad.append(f"{r['label']} [{a:#x}, {b:#x}): {n} byte(s) differ")
    ev = {"policy": f"{family}/{pol.get('schema')}", "target": target, "ranges": rows}
    if len(im.data) != len(stock):
        ev["size"], ev["stock_size"] = len(im.data), len(stock)
        return Check("V04-refuse-ranges", title, FAIL, f"image size {len(im.data):#x} differs from stock {len(stock):#x}", ev)
    if bad:
        # A USB write is refused outright over these ranges; an image meant for an external programmer may change them knowingly.
        st = FAIL if target == "usb" else WARN
        return Check("V04-refuse-ranges", title, st, f"{len(bad)} refuse range(s) changed ({'a USB write would be refused' if st == FAIL else 'programmer-only image'}): {bad[0]}", ev)
    return Check("V04-refuse-ranges", title, PASS, f"all {len(rows)} refuse ranges equal stock", ev)


def _zones(im: Img) -> list[tuple[str, int, int]]:
    named = [("stage 1/2 and stub", 0, im.desc_at), ("descriptor", im.desc_at, im.desc_at + DESCRIPTOR_SPAN),
             ("PM banks and pad", im.desc_at + DESCRIPTOR_SPAN, im.prefix), ("prefix, table, application", im.prefix, im.app_end)]
    named += [(f"partition {e.ident:04x}", e.addr, e.end) for e in sorted(im.ents, key=lambda e: e.addr)]
    t = im.trailer_at
    named += [("trailer CRC-32", t, t + 4), ("signature tail", t + 4, len(im.data))]
    out, pos = [], 0
    for name, lo, hi in sorted(named, key=lambda z: (z[1], z[2])):
        if lo > pos:
            out.append(("gap", pos, lo))
        if hi > lo:
            out.append((name, lo, hi))
        pos = max(pos, hi)
    return out


_SEALED_ZONES = ("stage 1/2 and stub", "PM banks and pad", "partition 0109", "partition 0817", "partition 0827", "signature tail")


def _affected(im: Img, family: str, lo: int, hi: int) -> list[dict]:
    """Trust-map checks (shared data) whose input range contains an offset of [lo, hi)."""
    fams = _json("data/trustmap/dell-up2718q.json")["families"]
    fam = fams.get(family, fams[DEFAULT_FAMILY])
    t, out = im.trailer_at, []
    hit = lambda a, b: a < hi and lo < b  # noqa: E731
    for c in fam["checks"]:
        k, rng = c["kind"], []
        if k == "boot-crc32":
            rng = [(im.prefix, im.app_end)]
        elif k == "trailer-crc32" and im.whole_at is None:
            rng = [(0, t)]
        elif k == "signature-tail" and im.whole_at is None:
            rng = [(0, t + 4)]
        elif k == "partition-crc16":
            rng = [(e.addr, e.end - 2) for e in im.ents if e.compressed and e.ident not in OPAQUE_IDS]
        elif k == "unchecked-prefix":
            rng = [(0, im.prefix)]
        if any(hit(a, b) for a, b in rng):
            out.append({"id": c["id"], "checker": c["checker"], "on_failure": c["on_failure"], "tag": c["tag"]})
    return out


def v05_trust(im: Img, stock: bytes | None, flds: list[Fld], family: str) -> Check:
    title = "trust-map classification of every changed byte"
    if stock is None:
        return _skip("V05-trust-classes", title, "no stock image supplied to compare against")
    if not im.usable:
        return _skip("V05-trust-classes", title, "image structure unusable (see V01)")
    if len(stock) != len(im.data):
        return Check("V05-trust-classes", title, FAIL, "image and stock differ in size", {"size": len(im.data), "stock_size": len(stock)})
    diff = _changed(stock, im.data)
    fld_bytes = {o for f in flds for o in range(f.offset, f.offset + f.width)}
    zones = _zones(im)
    rows: dict[str, dict] = {}
    for z, lo, hi in zones:
        rows[f"{z}@{lo:#x}"] = {"zone": z, "start": lo, "end": hi, "changed": 0, "in_computed_fields": 0, "first": None, "last": None}
    bad, warn = [], []
    zi = 0
    for o in sorted(diff):
        while not zones[zi][1] <= o < zones[zi][2]:
            zi += 1
        z, lo, hi = zones[zi]
        row = rows[f"{z}@{lo:#x}"]
        row["changed"] += 1
        row["first"] = o if row["first"] is None else row["first"]
        row["last"] = o
        in_f = o in fld_bytes
        row["in_computed_fields"] += in_f
    for row in rows.values():
        n, nf, z = row["changed"], row["in_computed_fields"], row["zone"]
        if not n:
            continue
        free = n - nf
        if z in _SEALED_ZONES and free:
            bad.append(f"{free} byte(s) changed in sealed zone '{z}' outside the computed fields (first {row['first']:#x})")
        elif z == "descriptor" and free:
            bad.append(f"{free} descriptor byte(s) changed that are not computed fields (first {row['first']:#x})")
        elif z == "gap" and free:
            warn.append(f"{free} byte(s) changed in unassigned space '{z}' at {row['first']:#x}")
        elif z == "trailer CRC-32" and not nf:
            bad.append("trailer CRC-32 changed but is not a computed field location")
    ev_rows = [r for r in sorted(rows.values(), key=lambda r: r["start"]) if r["changed"]]
    ev = {"changed_bytes": len(diff), "changed_sectors": len({o // SECTOR for o in diff}), "zones": ev_rows,
          "runs": [[a, b] for a, b in _runs(diff)][:64], "runs_total": len(_runs(diff)), "bad": bad, "warnings": warn}
    aff: dict[str, dict] = {}  # checks reading any changed offset (first 2000 runs)
    for a, b in _runs(diff)[:2000]:
        for c in _affected(im, family, a, b):
            aff[c["id"]] = c
    ev["checks_affected"] = [aff[k] for k in sorted(aff)]
    if bad:
        return Check("V05-trust-classes", title, FAIL, bad[0], ev)
    if warn:
        return Check("V05-trust-classes", title, WARN, warn[0], ev)
    return Check("V05-trust-classes", title, PASS, f"{len(diff)} changed byte(s) in {len(ev_rows)} zone(s), all in payload, computed or fill space" if diff else "image equals stock", ev)


def _signature(im: Img) -> dict | None:
    """Signature-tail shape of an image: shape only, never the signature itself (offsets and a 16-hex hash)."""
    t = im.trailer_at
    if t is None or t + 4 > len(im.data):
        return None
    rest = im.data[t + 4:]
    m = _DELL_SIG.search(rest[:4096])
    if m is not None:
        at = t + 4 + m.start()
        return {"family": "ecdsa-p521-132", "signature_at": at, "signature_len": DELL_HEX // 2, "signed_range": [0, t + 4], "tail_len": len(rest), "sig_sha256_16": _h16(m.group())}
    if len(rest) >= HP_SIG + HP_BLOCK:
        end = rest[HP_SIG + HP_BLOCK - 25:HP_SIG + HP_BLOCK]
        if len(rest) == HP_SIG + HP_BLOCK and set(end) <= set(b"mstar") and all(end[i] == end[i - 5] for i in range(5, 25)):
            at = t + 4
            return {"family": "rsa2048-786", "signature_at": at, "signature_len": HP_SIG, "signed_range": [0, at], "block_at": at + HP_SIG, "block_len": HP_BLOCK,
                    "tail_len": len(rest), "sig_sha256_16": _h16(rest[:HP_SIG]), "block_sha256_16": _h16(rest[HP_SIG:])}
    return None


def v06_signature(im: Img, stock: bytes | None, stock_im: Img | None) -> tuple[Check, dict]:
    title = "signature handling statement (carried, never recomputed)"
    if not im.usable:
        return _skip("V06-signature", title, "image structure unusable (see V01)"), {}
    sig = _signature(im)
    if sig is None:
        st = {"family": None, "status": "none", "statement": "no signature tail of a known shape; CRC-32 and sum tags only. Nothing to carry or recompute"}
        return Check("V06-signature", title, PASS, st["statement"], st), st
    st = dict(sig)
    st["statement"] = "carried unchanged from stock; never recomputed, stripped or forged here"
    if stock is None or stock_im is None or not stock_im.usable:
        st["status"] = "unknown"
        return Check("V06-signature", title, WARN, "no stock image: cannot say whether the carried signature is stale; it is never recomputed", st), st
    ssig = _signature(stock_im)
    if ssig is None:
        st["status"] = "added"
        return Check("V06-signature", title, FAIL, "the image has a signature tail the stock does not: nothing may add or forge one", st), st
    st["stock_sig_sha256_16"] = ssig["sig_sha256_16"]
    if ssig["family"] != sig["family"] or ssig["sig_sha256_16"] != sig["sig_sha256_16"] or ssig.get("block_sha256_16") != sig.get("block_sha256_16"):
        st["status"] = "altered"
        return Check("V06-signature", title, FAIL, "the signature material differs from stock: it must be carried byte for byte, never recomputed", st), st
    a, b = sig["signed_range"]
    sa, sb = ssig["signed_range"]
    same_range = len(stock) >= sb and stock[sa:sb] == im.data[a:b] and (a, b) == (sa, sb)
    st["signed_range_equals_stock"] = same_range
    moved = sig["signature_at"] != ssig["signature_at"]
    st["status"] = "carried-unchanged" if same_range else "stale-after-edit"
    if not same_range:
        st["statement"] = "carried unchanged from stock and STALE: the signed range was edited; the vendor updater would refuse this image; never recomputed, stripped or forged here"
        return Check("V06-signature", title, WARN, "signature carried stale (signed range edited)", st), st
    if moved:
        return Check("V06-signature", title, WARN, f"signature moved from {ssig['signature_at']:#x} to {sig['signature_at']:#x}", st), st
    return Check("V06-signature", title, PASS, "signature carried; signed range equals stock", st), st


def _sealed_regions(im: Img) -> list[tuple[str, int, int]]:
    out = [("boot", 0, im.prefix)]
    for e in sorted(im.ents, key=lambda e: e.addr):
        if e.ident in SEALED_IDS:
            out.append((f"partition-{e.ident:04x}", e.addr, e.end))
    t = im.trailer_at
    rest = im.data[t + 4:]
    n = len(rest.rstrip(b"\x00"))
    end = t + 4 + len(rest[:n].rstrip(b"\xff"))
    if end > t + 4:
        out.append(("trailer-text", t + 4, end))
    return out


def _masked(im: Img, flds: list[Fld], lo: int, hi: int) -> bytes:
    b = bytearray(im.data[lo:hi])
    for f in flds:
        if lo <= f.offset and f.offset + f.width <= hi:
            b[f.offset - lo:f.offset - lo + f.width] = bytes(f.width)
    return bytes(b)


def v09_sealed(im: Img, stock_im: Img | None, flds: list[Fld], sflds: list[Fld], manifest: dict | None) -> Check:
    title = "sealed-region fingerprints equal stock (computed overlay words masked)"
    if not im.usable:
        return _skip("V09-sealed", title, "image structure unusable (see V01)")
    mine = {r[0]: r for r in _sealed_regions(im)}
    rows, bad, warn = [], [], []
    if stock_im is not None and stock_im.usable:
        theirs = {r[0]: r for r in _sealed_regions(stock_im)}
        for rid in sorted(set(mine) | set(theirs)):
            if rid not in mine or rid not in theirs:
                bad.append(f"sealed region {rid} exists only in {'stock' if rid in theirs else 'the image'}")
                continue
            _, a, b = mine[rid]
            _, sa, sb = theirs[rid]
            x, y = _masked(im, flds, a, b), _masked(stock_im, sflds, sa, sb)
            same = x == y
            rows.append({"region": rid, "start": a, "length": b - a, "stock_start": sa, "stock_length": sb - sa, "sha256_16": _h16(x), "stock_sha256_16": _h16(y), "equal": same})
            if not same:
                bad.append(f"sealed region {rid} differs from stock ({b - a:#x} vs {sb - sa:#x} bytes)")
            elif a != sa:
                warn.append(f"sealed region {rid} moved from {sa:#x} to {a:#x}")
        ev = {"compared_with": "stock", "regions": rows, "bad": bad, "warnings": warn}
    elif manifest is not None:
        for e in manifest.get("sealed", []):
            a = int(str(e["start"]), 0)
            n = int(str(e["length"]), 0)
            h = e["hash"].removeprefix("sha256:")
            got = hashlib.sha256(im.data[a:a + n]).hexdigest()
            rows.append({"region": e["id"], "start": a, "length": n, "sha256_16": got[:16], "manifest_sha256_16": h[:16], "equal": got == h})
            if got != h:
                warn.append(f"sealed region {e['id']} differs from the manifest hash (computed overlay words may account for it; no stock to mask against)")
        ev = {"compared_with": "manifest", "regions": rows, "bad": bad, "warnings": warn}
    else:
        return _skip("V09-sealed", title, "neither a stock image nor a manifest to compare fingerprints with")
    if bad:
        return Check("V09-sealed", title, FAIL, bad[0], ev)
    if warn:
        return Check("V09-sealed", title, WARN, warn[0], ev)
    return Check("V09-sealed", title, PASS, f"{len(rows)} sealed region fingerprint(s) match", ev)


def _num(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else int(str(v), 0)


def v08_manifest(im: Img, stock: bytes | None, manifest: dict | None, build_report: dict | None) -> Check:
    title = "manifest and build-report consistency with the image"
    if manifest is None and build_report is None:
        return _skip("V08-manifest", title, "no manifest or build report supplied")
    bad, warn, ev = [], [], {}
    sha = hashlib.sha256(im.data).hexdigest()
    if manifest is not None:
        if manifest.get("schema") != "mstarfw.build/1":
            bad.append(f"manifest schema {manifest.get('schema')!r} is not mstarfw.build/1")
        try:
            size = _num(manifest["target"]["flash_bytes"])
            if size != len(im.data):
                bad.append(f"manifest flash_bytes {size:#x}, the image is {len(im.data):#x}")
            regs = []
            for sec in ("sealed", "payload", "computed"):
                for e in manifest.get(sec, []):
                    regs.append((e["id"], _num(e["start"]), _num(e["start"]) + _num(e["length"])))
            for e in manifest.get("fill", []):
                regs.append((f"fill-{_num(e['start']):x}", _num(e["start"]), _num(e["end"])))
            ids = [r[0] for r in regs]
            bad += [f"duplicate region id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
            pos = 0
            for rid, a, b in sorted(regs, key=lambda r: (r[1], r[2])):
                if a > pos:
                    bad.append(f"manifest regions leave a gap [{pos:#x}, {a:#x}) before {rid}")
                elif a < pos:
                    bad.append(f"manifest regions overlap at {rid} ({a:#x})")
                pos = max(pos, b)
            if pos != size:
                bad.append(f"manifest regions end at {pos:#x}, flash is {size:#x}")
            for e in manifest.get("sealed", []):
                h = e.get("hash", "")
                if not (h.startswith("sha256:") and len(h) == 71):
                    bad.append(f"sealed {e.get('id')}: malformed hash")
            if stock is not None:
                b = (manifest.get("base") or {}).get("sha256_image") or (manifest.get("base") or {}).get("sha256")
                if b not in (None, hashlib.sha256(stock).hexdigest()):
                    bad.append("manifest base sha256 differs from the stock image supplied")
            ev["manifest"] = {"name": manifest.get("name"), "regions": len(regs), "sealed": len(manifest.get("sealed", []))}
            ex = manifest.get("expect", {})
            if ex and stock is not None and len(stock) == len(im.data):
                sectors = sorted({o // SECTOR * SECTOR for o in _changed(stock, im.data)})
                ev["footprint"] = {"changed_sectors": len(sectors), "expect": ex}
                if "changed_sectors" in ex and len(sectors) != ex["changed_sectors"]:
                    bad.append(f"expect: {len(sectors)} changed sector(s), declared exactly {ex['changed_sectors']}")
                if "changed_sectors_max" in ex and len(sectors) > ex["changed_sectors_max"]:
                    bad.append(f"expect: {len(sectors)} changed sector(s), declared at most {ex['changed_sectors_max']}")
                for f in ex.get("forbidden", []):
                    if _num(f) // SECTOR * SECTOR in sectors:
                        bad.append(f"expect: forbidden sector {_num(f) // SECTOR * SECTOR:#x} changed")
            elif ex:
                warn.append("expect declared but no stock image to count changed sectors")
        except (KeyError, ValueError, TypeError) as exc:
            bad.append(f"manifest unreadable: {exc!r}")
    if build_report is not None:
        o = build_report.get("output_sha256")
        ev["build_report"] = {"output_sha256": o, "image_sha256": sha}
        if o is not None and o != sha:
            bad.append("build report output_sha256 differs from the image's sha256")
        if build_report.get("size") not in (None, len(im.data)):
            bad.append("build report size differs from the image length")
    ev["bad"], ev["warnings"] = bad, warn
    if bad:
        return Check("V08-manifest", title, FAIL, bad[0], ev)
    if warn:
        return Check("V08-manifest", title, WARN, warn[0], ev)
    return Check("V08-manifest", title, PASS, "manifest and report agree with the image", ev)


Judge = Callable[[bytes], "tuple[bool, str]"]


def v10_judge(im: Img, judge: Judge | None) -> Check:
    title = "emulator boot judge (loader emulation) accepts the image"
    if judge is None:
        return _skip("V10-boot-judge", title, "no judge supplied: the loader emulation lives in fwtool and mstarfw does not import it; pass judge=... (see tests) or run the Rust emu separately")
    try:
        ok, why = judge(im.data)
    except Exception as exc:  # a judge that raises is a failed judgement, not a crash of the suite
        return Check("V10-boot-judge", title, FAIL, f"judge raised {type(exc).__name__}: {exc}", {"error": type(exc).__name__}, "[C]")
    return Check("V10-boot-judge", title, PASS if ok else FAIL, why, {"accepted": bool(ok)})


# ---------------------------------------------------------------- the suite

def verify(image: bytes, *, stock: bytes | None = None, manifest: dict | None = None, build_report: dict | None = None,
           family: str | None = None, target: str = "usb", judge: Judge | None = None) -> dict:
    """Run every verifier and return the report dict (see `SCHEMA`). Never raises on a damaged image: damage is a fail."""
    im = parse(image)
    family = family or (WHOLE_FILE_FAMILY if im.whole_at is not None else DEFAULT_FAMILY)
    stock_im = parse(stock) if stock is not None else None
    checks = [v01_structure(im, stock_im)]
    c2, flds = v02_fields(im, family)
    checks += [c2, v03_crc_cross(im, flds), v04_policy(im, stock, family, target)]
    sflds = evaluate_fields(stock_im, family) if stock_im is not None and stock_im.usable else []
    checks.append(v05_trust(im, stock, flds, family))
    c6, sigstate = v06_signature(im, stock, stock_im)
    checks += [c6, v08_manifest(im, stock, manifest, build_report), v09_sealed(im, stock_im, flds, sflds, manifest), v10_judge(im, judge)]
    checks.sort(key=lambda c: c.id)
    counts = {s: sum(c.status == s for c in checks) for s in (PASS, FAIL, WARN, SKIP)}
    rep = {
        "schema": SCHEMA, "verifier_version": VERIFIER_VERSION,
        "image": {"size": len(image), "sha256": hashlib.sha256(image).hexdigest(), "family": family, "target": target},
        "inputs": {"stock_sha256": hashlib.sha256(stock).hexdigest() if stock is not None else None, "manifest": manifest is not None,
                   "build_report": build_report is not None, "judge": judge is not None},
        "independence": "own parser, own CRC-32/CRC-16 (two formulations each), own expression evaluator; only the field table, layout policy and trust-map JSON are shared with the builder",
        "checks": [c.as_dict() for c in checks],
        "ran": [c.id for c in checks if c.status != SKIP],
        "skipped": [{"id": c.id, "reason": c.summary} for c in checks if c.status == SKIP],
        "signature": sigstate,
        "summary": counts,
        "complete": counts[SKIP] == 0,  # false when any verifier was skipped: a skip is never a pass
        "verdict": FAIL if counts[FAIL] else (WARN if counts[WARN] else PASS),
    }
    rep["report_sha256"] = hashlib.sha256(json.dumps(rep, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return rep


def render(rep: dict) -> str:
    return json.dumps(rep, sort_keys=True, indent=1) + "\n"


def parser():
    """The argparse parser of `python -m mstarfw.build.verify`."""
    import argparse
    ap = argparse.ArgumentParser(prog="mstarfw.build.verify", description="Run the build verifiers on IMAGE and print a JSON report. "
                                 "Access: reads files; writes the report to a new file only with --out. Exit 1 when the verdict is fail.")
    ap.add_argument("image", help="the image to check")
    ap.add_argument("--stock", help="the original image to compare with")
    ap.add_argument("--manifest", help="the build manifest (JSON)")
    ap.add_argument("--report", help="a build report JSON with output_sha256")
    ap.add_argument("--target", choices=("usb", "programmer"), default="usb", help="how the image will be written")
    ap.add_argument("--family", help="device family (default: Dell UP3218K for a file with its layout, else Dell UP2718Q)")
    ap.add_argument("--out", help="write the report to this new file instead of stdout (never overwritten)")
    return ap


def main(argv: list[str] | None = None) -> int:
    """`python -m mstarfw.build.verify IMAGE [--stock S] [--manifest M] [--report R] [--target usb|programmer] [--out FILE]` (read only; the report goes to stdout or a NEW file)."""
    a = parser().parse_args(argv)
    rd = lambda p: Path(p).read_bytes() if p else None  # noqa: E731
    js = lambda p: json.loads(Path(p).read_text(encoding="utf-8")) if p else None  # noqa: E731
    rep = verify(Path(a.image).read_bytes(), stock=rd(a.stock), manifest=js(a.manifest), build_report=js(a.report), family=a.family, target=a.target)
    text = render(rep)
    if a.out:
        with open(a.out, "x", encoding="utf-8") as f:  # never overwrites
            f.write(text)
    else:
        sys.stdout.write(text)
    return 1 if rep["verdict"] == FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
