"""Finders for the signature, power/PQ blocks, FALD, overdrive and preset blocks."""

from __future__ import annotations

import struct

from .model import Descriptor
from .reference import pq_eotf
from .scan import _all_hits, _Ctx, _monotone, _read, _sig_hits


def _fixed_head(c: _Ctx, d: Descriptor, n_hint: int | None = None) -> list[int]:
    return _sig_hits(c.app, d, 6)


def _lut1_valid(v) -> bool:
    return len(v) == 512 and v[0] == 0 and _monotone(v) and 0 < v[-1] <= 65535


def _find_signature(c: _Ctx, d: Descriptor) -> None:
    if d.validator == "lut1":
        for h in _fixed_head(c, d):
            v = _read(c.app, h, "u32", 512)
            if v and _lut1_valid(v):
                c.add(d, d.id, h, v, "signature", "exact", "")
                return
        a = c.u32()
        n = len(a)
        for j in range(n - 512):
            if a[j] == 0 and 50000 < a[j + 511] <= 65535 and a[j + 1] <= 16 and _lut1_valid(a[j:j + 512]):
                c.add(d, d.id, 4 * j, tuple(a[j:j + 512]), "structural", "likely", "no signature hit; first u32[512] run that is monotone from 0 to a peak above 50000")
                return
        c.miss(d.id, "no signature hit and no monotone u32[512] run starting at 0 with a peak above 50000")
        return
    hits = _fixed_head(c, d)
    if d.validator == "sel":
        for h in hits:
            blocks = [_read(c.app, h + 512 * k, "u16", 256) for k in range(9)]
            if all(b and b[0] == 0 and _monotone(b) for b in blocks):
                ids = d.table_ids()
                for k, b in enumerate(blocks):
                    c.add(d, ids[k], h + 512 * k, b, "signature", "exact" if k == 0 else "likely", "", scale=16383)
                return
        for tid in d.table_ids():
            c.miss(tid, "the linear select table's first bytes were not found (absent from the Dough images)")
        return
    if not hits:
        c.miss(d.id, "the first bytes of the Dell table were not found (the table may exist with other values; no structural finder)")
        return
    h = hits[0]
    if d.id == "dlc16_default" and "_ycc_end" in c.__dict__:
        want = c.__dict__["_ycc_end"]
        if want in hits:
            h = want
            hits = [want]
    n = d.count or 0
    v = _read(c.app, h, d.dtype, n)
    if v is None:
        c.miss(d.id, "hit too close to the end of the image")
        return
    if d.validator == "u8curve16" and not (v[0] <= 16 and v[-1] >= 200):
        c.miss(d.id, "short signature hit did not look like a 16-point luma curve")
        return
    if d.validator == "postlut":
        w = _unpack_post_lut(bytes(v))
        if not _monotone(w[:256]):
            c.miss(d.id, "packed post LUT decodes to a non-monotone ramp")
            return
        c.add(d, d.id, h, v, "signature", "exact", "decoded to 256 x 14-bit words", shape=(256,), values=[x / 16383 for x in w[:256]], extra={"packed": bytes(v).hex()})
        return
    note = f"{len(hits)} signature hits at {[hex(x) for x in hits]} (one used)" if len(hits) > 1 else ""
    conf = "exact" if len(hits) == 1 else "ambiguous"
    c.add(d, d.id, h, v, "signature", conf, note)


def _unpack_post_lut(raw: bytes) -> list[int]:
    """320 packed bytes to the 14-bit words the hardware gets (rt 0x207906 as read in the repo)."""

    def step(prev, byte, low2):
        return ((prev >> 6) + (byte >> 4)) * 64 + (byte & 0xF) * 4 + low2

    out: list[int] = []
    for group in range(0, 0x136, 5):
        lows = raw[group]
        for j in range(4):
            byte = raw[group + 1 + j]
            low2 = (lows >> (2 * j)) & 3
            out.append((byte * 4 + low2) * 16 if not out else step(out[-1], byte, low2))
    for j in range(8):
        out.append(step(out[-1], raw[0x137 + j], ((raw[0x136] >> j) & 1) * 2))
    out.append(step(out[-1], raw[0x13F], 0))
    return [v & 0xFFFF for v in out]


def _find_pow_block(c: _Ctx, d: Descriptor) -> None:
    exp_head = struct.pack("<8H", *[65535 - 16 * k for k in range(8)])
    hits = _all_hits(c.app, exp_head, 16)
    pair = next(((a, b) for a in hits for b in hits if b - a == 0x908), None)
    if pair is None:
        for t in ("pow_exp_oetf", "pow_log_oetf", "pow_exp_knee", "pow_log_knee"):
            c.miss(t, "no pair of 386-entry exp tables 0x908 bytes apart was found")
        return
    a, b = pair
    for tid, off, dt, n in (("pow_exp_oetf", a, "u16", 386), ("pow_log_oetf", a + 0x304, "u32", 385), ("pow_exp_knee", b, "u16", 386), ("pow_log_knee", b + 0x304, "u32", 385)):
        v = _read(c.app, off, dt, n)
        if v is None or not (_monotone(v[::-1])):
            c.miss(tid, "table at the expected offset is not monotone decreasing")
            continue
        c.add(c.cat[tid], tid, off, v, "anchored", "likely", "sizes taken from the Dell address gaps")


def _fw_pq(mant, shift, x: int) -> int:
    """The firmware's table PQ EOTF (rt 0x2b66f5): code x (0..0xFFFF) to a 32-bit value, 0xFFF00000 = 10000 nit."""
    if x == 0:
        return 0
    x = min(x, 0xFFFF)
    e, y = 0, x
    while y > 0x7F:
        y >>= 1
        e += 1
    i = e * 64 + (x >> e)
    frac = x & ((1 << e) - 1)
    m0, m1 = mant[i], mant[i + 1]
    s0, s1 = shift[i], shift[i + 1]
    if s0 != s1:
        m1 <<= 1
    if s0 < e:
        return (m0 << s0) + (((m1 - m0) * frac) >> (e - s0))
    return (m0 << s0) + (((m1 - m0) * frac) << (s0 - e))


def _lut0_grid(edges, counts) -> list[int]:
    pos, x = [], 0
    for s, n in enumerate(counts):
        step = (edges[s + 1] - edges[s] + (n >> 1)) // n
        for _ in range(n):
            pos.append(x)
            x += step
    return [p for p in pos if p <= 0xFF00]


def _find_pq_block(c: _Ctx, d: Descriptor) -> None:
    edges_pat = struct.pack("<17I", *([0] + [2**k - 1 for k in range(1, 17)]))
    hits = _all_hits(c.app, edges_pat, 4)
    ids = ("pq_eotf_shift", "pq_eotf_mantissa", "pq_segment_edges", "pq_segment_counts", "pq_eotf_lut0")
    if not hits:
        for t in ids:
            c.miss(t, "the segment-edge table (0, 1, 3, 7 ... 65535) was not found")
        return
    eo = hits[0]
    counts = _read(c.app, eo + 68, "u32", 16)
    if counts is None or sum(counts) != 512:
        for t in ids:
            c.miss(t, "the point counts after the edge table do not sum to 512")
        return
    mo, so = eo - 0x582, eo - 2 * 0x582
    mant, shift = _read(c.app, mo, "u16", 705), _read(c.app, so, "u16", 705)
    edges = _read(c.app, eo, "u32", 17)
    c.add(c.cat["pq_segment_edges"], "pq_segment_edges", eo, edges, "model-exact", "exact")
    c.add(c.cat["pq_segment_counts"], "pq_segment_counts", eo + 68, counts, "anchored", "likely")
    if mant is None or shift is None:
        c.miss("pq_eotf_shift", "table offsets fall outside the image")
        c.miss("pq_eotf_mantissa", "table offsets fall outside the image")
        c.miss("pq_eotf_lut0", "needs the mantissa and shift tables")
        return
    c.add(c.cat["pq_eotf_mantissa"], "pq_eotf_mantissa", mo, mant, "anchored", "likely", "0x582 bytes before the edge table")
    c.add(c.cat["pq_eotf_shift"], "pq_eotf_shift", so, shift, "anchored", "likely", "2 x 0x582 bytes before the edge table")
    grid = _lut0_grid(edges, counts)
    try:
        vals = [min(_fw_pq(mant, shift, p), 0xFFFF0000) for p in grid]
    except IndexError:
        c.miss("pq_eotf_lut0", "mantissa/shift tables are too short for the grid")
        return
    err = max(abs(v / 0xFFF00000 - pq_eotf(p / 0xFF00)) for v, p in zip(vals, grid))
    if err > 0.005:
        c.miss("pq_eotf_lut0", f"derived curve deviates {err:.4f} from ST 2084: the mantissa/shift offsets do not hold here")
        return
    c.add(c.cat["pq_eotf_lut0"], "pq_eotf_lut0", mo, vals, "derived", "likely", f"max deviation from ST 2084 {err:.2e} of 10000 nit", xs=[p / 0xFF00 for p in grid])


def _find_fald(c: _Ctx, d: Descriptor) -> None:
    """Zone-backlight curves. A hit on the Dell head bytes is reliable; a curve read at the Dell offset from a generic
    0..255 ramp is only a guess (the Dough images have such ramps but no backlight curves), so it is `ambiguous`."""
    rel = {"fald_identity": 0, "fald_vivid_output": 0x100, "fald_normal_output": 0x200, "fald_test_image_input": -0x700}
    if d.id == "fald_identity":
        hits = _all_hits(c.app, bytes(range(256)), 8)
        if not hits:
            c.miss(d.id, "no 0..255 identity ramp found")
            return
        best, conf = hits[0], "ambiguous"
        for h in hits:
            for r, tid in ((0x100, "fald_vivid_output"), (0x200, "fald_normal_output")):
                sig = bytes.fromhex(c.cat[tid].signature_hex or "")
                if sig and c.app[h + r:h + r + len(sig)] == sig:
                    best, conf = h, "likely"
        c.add(d, d.id, best, tuple(range(256)), "structural", conf, f"{len(hits)} identity ramps in the image; "
              + ("chosen because a Dell backlight curve follows it" if conf == "likely" else "no Dell backlight curve follows any of them, so the choice is a guess"))
        return
    for h in _fixed_head(c, d):
        v = _read(c.app, h, "u8", 256)
        if v and v[-1] == 255 and _monotone(v):
            c.add(d, d.id, h, v, "signature", "exact", "")
            return
    base = c.found.get("fald_identity")
    if base is not None:
        v = _read(c.app, base.offset + rel[d.id], "u8", 256)
        if v is not None and v[-1] == 255 and _monotone(v):
            if max(abs(x - i) for i, x in enumerate(v)) <= 1:
                c.miss(d.id, "the curve at the Dell offset equals the identity ramp: no backlight curve of this kind here")
                return
            c.add(d, d.id, base.offset + rel[d.id], v, "anchored", "ambiguous", "read at the Dell offset from a 0..255 ramp; the head bytes differ from the Dell curve, so this may not be the same table")
            return
    c.miss(d.id, "neither the Dell head bytes nor a monotone curve at the Dell offset from the identity ramp was found")


def _od_decode(raw: bytes) -> list[list[int]]:
    grid = [[0] * 32 for _ in range(33)]
    for off, size, key_at, p0, c0 in ((0, 272, 9, 0, 0), (272, 272, 19, 0, 1), (544, 256, 29, 1, 0), (800, 256, 39, 1, 1)):
        bank = raw[off:off + size]
        key = bank[key_at]
        for i, b in enumerate(bank):
            r, col = divmod(i, 16)
            grid[p0 + 2 * r][c0 + 2 * col] = b if i == key_at else b ^ key
    return grid


def _od_diag_hits(raw: bytes) -> int:
    n = 0
    for r in range(16):
        n += (raw[17 * r] ^ raw[9]) == 16 * r if 17 * r != 9 else raw[9] == 16 * r
        i = 800 + 17 * r
        n += (raw[i] ^ raw[839]) == 8 + 16 * r if i != 839 else raw[839] == 8 + 16 * r
    return n


def _find_overdrive(c: _Ctx, d: Descriptor) -> None:
    a = c.app
    cands: list[tuple[int, str]] = []
    if d.signature_hex:
        cands = [(h, "signature") for h in _sig_hits(a, d, 8)]
    cands = [(h, how) for h, how in cands if h + 1056 <= len(a) and _od_diag_hits(a[h:h + 1056]) >= 28]
    if not cands:
        n = len(a) - 1056
        for h in range(n):  # cheap prefilter: bank A cell (0,0) decodes to 0, so byte 0 equals the key at byte 9
            if a[h] == a[h + 9] and (a[h + 17] ^ a[h + 9]) == 16 and _od_diag_hits(a[h:h + 1056]) >= 28:
                cands.append((h, "structural"))
                if len(cands) >= 8:
                    break
    if not cands:
        c.miss(d.id, "no 1056-byte block whose decoded diagonal equals the code was found")
        return
    h, how = cands[0]
    raw = a[h:h + 1056]
    grid = _od_decode(raw)
    flat = [x for row in grid for x in row]
    extra = {"stored_hex_head": raw[:16].hex(), "copies": [x[0] for x in cands]}
    note = f"{len(cands)} copies at {[hex(x[0]) for x in cands]}" if len(cands) > 1 else ""
    c.add(d, d.id, h, flat, how, "exact" if how == "signature" else "likely", note, shape=(33, 32), extra=extra)


def _find_preset_block(c: _Ctx, d: Descriptor) -> None:
    key = "_preset_anchor"
    if key not in c.__dict__:
        hits = _sig_hits(c.app, c.cat["six_axis_other"], 1)
        c.__dict__[key] = hits[0] if hits else -1
    anchor = c.__dict__[key]
    if anchor < 0:
        c.miss(d.id, "the Dell preset block (72 bytes of six-axis records before the Standard matrix) was not found; Dell-only layout")
        return
    rel = {"six_axis_other": 0, "six_axis_movie": 0x24, "six_axis_game": 0x36, "preset_matrix_standard": 0x48, "preset_matrix_game": 0xC8, "preset_matrix_movie": 0x108}[d.id]
    off = anchor + rel
    if d.id.startswith("six_axis"):
        v = _read(c.app, off, "u8", 18)
        c.add(d, d.id, off, v, "signature", "exact" if d.id == "six_axis_other" else "likely", "Dell layout", shape=(3, 6), scale=1)
    else:
        v = _read(c.app, off, "s16", 9)
        if v is None or not all(abs(x) < 4096 for x in v) or max(abs(v[0]), abs(v[4]), abs(v[8])) < 512:
            c.miss(d.id, "the matrix at the Dell offset from the six-axis block is not plausible here")
            return
        c.add(d, d.id, off, v, "anchored", "likely", "at the Dell offset from the six-axis block", shape=(3, 3))
