"""Finders for the gamma family, model-exact tables, the anchored small table, YCC and ROM matrices, gamut."""

from __future__ import annotations

import struct

from .model import Descriptor
from .reference import D65, _MODELS, gamma_entries, rgb_to_ycc_matrix, ycc_to_rgb_matrix
from .scan import _all_hits, _Ctx, _monotone, _read, _sig_hits


def _gamma_valid(v) -> bool:
    return v[0] == 0 and v[255] == 16320 and _monotone(v)


def _degamma_valid(v) -> bool:
    return v[0] == 0 and v[255] == 65280 and _monotone(v)


def _fit_power(v, full: float, inverse: bool) -> tuple[float, float]:
    best = (1e9, 0.0)
    for g100 in range(100, 400, 1):
        g = g100 / 100
        e = max(abs(v[i] / full - ((i / 255) ** g if inverse else (i / 255) ** (1 / g))) for i in range(256))
        if e < best[0]:
            best = (e, g)
    return best


def _find_gamma_family(c: _Ctx, d: Descriptor | None = None) -> None:
    names = [("srgb", None), ("1.8", 1.8), ("2.0", 2.0), ("2.2", 2.2), ("2.4", 2.4), ("2.6", 2.6)]
    models = {n: struct.pack("<256H", *gamma_entries(p)) for n, p in names}
    anchor = None
    for n, _p in names:
        h = c.app.find(models[n])
        if h >= 0:
            anchor = h
            break
    ids_g = {f"gamma_{n}": c.cat[f"gamma_{n}"] for n, _ in names}
    if anchor is None:
        mv = memoryview(c.app)[: len(c.app) - len(c.app) % 2].cast("H")
        for j in range(len(mv) - 256):
            if mv[j] == 0 and mv[j + 255] == 16320 and _gamma_valid(mv[j:j + 256]):
                anchor = 2 * j
                break
    if anchor is None:
        for tid in list(ids_g) + [f"degamma_{n}" for n, _ in names]:
            c.miss(tid, "no gamma table equal to the sRGB, 1.8, 2.0, 2.2, 2.4 or 2.6 model was found")
        return
    start = anchor
    while start - 0x200 >= 0:
        prev = _read(c.app, start - 0x200, "u16", 256)
        if prev is None or not _gamma_valid(prev):
            break
        start -= 0x200
    runs = []
    pos = start
    while True:
        v = _read(c.app, pos, "u16", 256)
        if v is None or not _gamma_valid(v):
            break
        runs.append((pos, v))
        pos += 0x200
    # the de-gamma run follows directly (Dell, LG, Dough all place it right after)
    dpos, druns = pos, []
    while True:
        v = _read(c.app, dpos, "u16", 256)
        if v is None or not _degamma_valid(v):
            break
        druns.append((dpos, v))
        dpos += 0x200
    exact = {models[n]: n for n, _ in names}
    suffix_of: list[str] = []
    extra_n = 0
    for k, (off, v) in enumerate(runs):
        key = struct.pack("<256H", *v)
        if key in exact:
            suf = exact[key]
            c.add(c.cat[f"gamma_{suf}"], f"gamma_{suf}", off, v, "model-exact" if k == anchor_index(runs, anchor) else "anchored", "exact",
                  f"equals the {suf} model" if suf != "srgb" else "equals the sRGB model")
        else:
            extra_n += 1
            suf = f"extra{extra_n}"
            err, g = _fit_power(v, 16320, False)
            d = c.cat["gamma_extra"]
            note = f"no named model matches; nearest plain power law 1/{g:.2f} off by {err:.4f} of full scale"
            c.add(d, f"gamma_{suf}", off, v, "anchored", "likely", note)
        suffix_of.append(suf)
    for k, (off, v) in enumerate(druns):
        suf = suffix_of[k] if k < len(suffix_of) else f"extra{k + 1}"
        desc = c.cat.get(f"degamma_{suf}") or c.cat["degamma_extra"]
        err, g = _fit_power(v, 65280, True)
        conf = "likely" if len(druns) == len(runs) else "ambiguous"
        note = f"paired with gamma_{suf} by position; nearest power law x^{g:.2f} off by {err:.4f} of full scale"
        c.add(desc, f"degamma_{suf}", off, v, "anchored", conf, note)
    if len(druns) != len(runs):
        for tid in list(c.found):
            if tid.startswith("degamma_"):
                c.found[tid].note += f" (gamma run {len(runs)} tables but de-gamma run {len(druns)}: pairing uncertain)"
    for n, _ in names:
        for pre in ("gamma", "degamma"):
            if f"{pre}_{n}" not in c.found:
                c.miss(f"{pre}_{n}", "not in this image" if pre == "gamma" or n not in suffix_of else "no matching de-gamma table in the run")


def anchor_index(runs, anchor) -> int:
    for i, (off, _v) in enumerate(runs):
        if off == anchor:
            return i
    return -1


def _near_u32(c: _Ctx, m: list[int], rel: float = 0.03) -> tuple[int, float, float] | None:
    """4-aligned u32 run that follows the model after a global scale k (within `rel` of the model's top), or None."""
    a, n = c.u32(), len(m)
    top, mid = max(m if m[0] != 0xFFFFFFFF else m[1:]), n // 2
    if m[mid] == 0 or m[mid] == 0xFFFFFFFF:
        return None
    probes = [(q, m[q]) for q in (n // 8, n // 4, 3 * n // 4, n - 1) if m[q] != 0xFFFFFFFF]
    for j in range(len(a) - n):
        am = a[j + mid]
        if am == 0:
            continue
        k = am / m[mid]
        if not 0.1 < k < 10:
            continue
        tol = rel * k * top
        if any(abs(a[j + q] - k * mv) > tol for q, mv in probes):
            continue
        err = max(abs(a[j + i] - k * m[i]) for i in range(1 if m[0] == 0xFFFFFFFF else 0, n))
        if err <= tol:
            return 4 * j, k, err / (k * top)
    return None


def _find_model_exact(c: _Ctx, d: Descriptor) -> None:
    entries = _MODELS[d.model]()
    pat = struct.pack(f"<{len(entries)}I", *entries)
    hits = _all_hits(c.app, pat)
    if not hits:
        near = _near_u32(c, entries)
        if near is None:
            c.miss(d.id, "no table equal to, or within 3 percent of, the model was found")
            return
        off, k, err = near
        raw = _read(c.app, off, "u32", len(entries))
        c.add(d, d.id, off, raw, "structural", "likely", f"not equal to the model: follows it scaled by {k:.4g} within {err:.2%} of full scale", extra={"model_scale": k})
        return
    note = f"{len(hits)} identical copies at {[hex(h) for h in hits]} (first used)" if len(hits) > 1 else ""
    c.add(d, d.id, hits[0], entries, "model-exact", "exact", note, extra={"copies": hits})


def _find_small_table(c: _Ctx, d: Descriptor) -> None:
    lt = c.found.get("log_table")
    if lt is None:
        c.miss(d.id, "needs the log table as its anchor")
        return
    off = lt.offset + 1249 * 4
    v = _read(c.app, off, "u32", 514)
    if v is None or v[0] != 0 or v[1] != 1 or v[2] != 0 or not _monotone(v[2:]) or v[-1] != 511:
        c.miss(d.id, "the words after the log table do not have the expected shape (0, 1, 0, 12, ... 511)")
        return
    c.add(d, d.id, off, v, "anchored", "likely", "directly after the log table; the generator is unknown")


def _find_ycc(c: _Ctx, d: Descriptor) -> None:
    sets_model = {}
    for k, (n, lim) in {1: ("BT.601", True), 2: ("BT.709", True), 5: ("BT.601", False), 6: ("BT.709", False), 7: ("BT.2020", False)}.items():
        sets_model[k] = ycc_to_rgb_matrix(n, lim)
    for k, (n, lim) in {10: ("BT.709", True), 11: ("BT.2020", True), 12: ("BT.601", False), 13: ("BT.709", False), 14: ("BT.2020", False)}.items():
        sets_model[k] = rgb_to_ycc_matrix(n, lim)
    bases = {}
    for k, m in sets_model.items():
        pat = struct.pack("<9f", *[round(round(x * 1024) / 1024, 4) for x in m])
        for h in _all_hits(c.app, pat, 4):
            b = h - 36 * k
            if b >= 0:
                bases.setdefault(b, []).append(k)
    ident = struct.pack("<9f", 1, 0, 0, 0, 1, 0, 0, 0, 1)
    good = [(b, ks) for b, ks in bases.items() if c.app[b:b + 36] == ident and b + 36 * 15 <= len(c.app)]
    if not good:
        for tid in d.table_ids():
            c.miss(tid, "no float32 block of standard YCbCr matrices with a leading identity set was found")
        return
    b, ks = max(good, key=lambda x: len(x[1]))
    v15 = _read(c.app, b + 36 * 15, "f32", 9)
    has16 = bool(v15) and abs(v15[0] - 1.168) < 1e-3 and v15[0] == v15[4] == v15[8] and not any(v15[i] for i in (1, 2, 3, 5, 6, 7))
    c.__dict__["_ycc_end"] = b + 36 * (16 if has16 else 15)
    if not has16:
        c.miss(d.table_ids()[15], "this image's block has 15 sets (the Dell layout)")
    for k in range(16 if has16 else 15):
        v = _read(c.app, b + 36 * k, "f32", 9)
        c.add(d, d.table_ids()[k], b + 36 * k, v, "model-exact" if k in ks else "anchored", "exact" if k in ks else "likely",
              "block base derived from sets " + ",".join(map(str, sorted(ks))), shape=(3, 3), values=v)


def _rom_record_ok(v) -> bool:
    return v[2] == 0 and v[6] == 0 and v[1] == v[4] == v[7] and v[1] in (1024, 1142, 1196) and abs(v[0]) < 4096 and abs(v[3]) < 4096 and abs(v[5]) < 4096 and 0 < v[8] < 4096


def _find_rom_csc(c: _Ctx, d: Descriptor) -> None:
    base = None
    how = "signature"
    if d.signature_hex:
        for h in _sig_hits(c.app, d, 4):
            v = _read(c.app, h, "s16", 9)
            if v and _rom_record_ok(v):
                base = h
                break
    if base is None:
        how = "structural"
        a, n = c.app, len(c.app)
        best_run = (0, 0)
        # scan 2-aligned s16 records; keep the longest run of consecutive valid 18-byte records
        mv = memoryview(a)[: n - n % 2].cast("H")
        gains = (1024, 1142, 1196)
        for j in range(len(mv) - 9):
            g = mv[j + 1]
            if g in gains and mv[j + 4] == g and mv[j + 7] == g and mv[j + 2] == 0 and mv[j + 6] == 0:
                off = 2 * j
                run = 0
                while off + 18 <= n:
                    v = struct.unpack_from("<9h", a, off)
                    if not _rom_record_ok(v):
                        break
                    run += 1
                    off += 18
                if run > best_run[1]:
                    best_run = (2 * j, run)
                if run >= 4:
                    break
        if best_run[1] < 4:
            for tid in d.table_ids():
                c.miss(tid, "no run of at least 4 ROM YCC-to-RGB records was found")
            return
        base = best_run[0]
        count = best_run[1]
    else:
        count = 10
        while base + 18 * (count + 1) <= len(c.app) and count < 16 and _rom_record_ok(_read(c.app, base + 18 * count, "s16", 9)):
            count += 1
    ids = d.table_ids()
    for k in range(min(count, len(ids))):
        v = _read(c.app, base + 18 * k, "s16", 9)
        if not _rom_record_ok(v):
            c.miss(ids[k], "record does not have the (a, g, 0, b, g, c, 0, g, d) shape")
            continue
        note = f"found by {how}" + ("" if count == 10 else f"; the run has {count} records, labels by position are a guess")
        c.add(d, ids[k], base + 18 * k, v, "signature" if how == "signature" else "structural", "exact" if how == "signature" and count == 10 else "likely", note, shape=(3, 3))
    for k in range(count, len(ids)):
        c.miss(ids[k], f"the run in this image has only {count} records")


def _plausible_primaries(v) -> bool:
    if v is None or not all(0 < x < 1 for x in v):
        return False
    rx, ry, gx, gy, bx, by, wx, wy = v
    return rx > 0.55 and ry < 0.4 and gy > 0.55 and gx < 0.4 and by < 0.2 and bx < 0.25 and 0.28 < wx < 0.36 and 0.3 < wy < 0.36


def _find_gamut(c: _Ctx, d: Descriptor) -> None:
    # the three source records are searched by their float values (the flag before them is u32 in the Dell
    # image and one byte in the LG and Dough images); the panel record is searched near the ROM matrix block
    if d.id == "gamut_panel":
        rc = c.found.get("rom_csc_601_limited")
        if rc is None:
            c.miss(d.id, "searched near the ROM matrix block, which was not found")
            return
        lo = rc.offset + 0xB4
        for off in range(lo, min(lo + 0x180, len(c.app) - 32)):
            v = _read(c.app, off, "f32", 8)
            if _plausible_primaries(v):
                c.add(d, d.id, off, v, "structural", "likely", f"first plausible primaries after the ROM matrices (0x{off - rc.offset:X} after the block; Dell 0xF4)", shape=(4, 2), values=v)
                return
        c.miss(d.id, "no plausible primaries record within 0x180 bytes of the ROM matrices")
        return
    ref = {"gamut_srgb": (0.64, 0.33, 0.30, 0.60, 0.15, 0.06), "gamut_bt2020": (0.708, 0.292, 0.170, 0.797, 0.131, 0.046),
           "gamut_adobergb": (0.64, 0.33, 0.21, 0.71, 0.15, 0.006)}[d.id]
    pat = struct.pack("<8f", *ref, *D65)
    h = c.app.find(pat)
    if h < 0:
        c.miss(d.id, "no primaries record equal to the standard (as the Dell stores it) was found")
        return
    v = _read(c.app, h, "f32", 8)
    flag = c.app[h - 4:h].hex() if h >= 4 else ""
    c.add(d, d.id, h, v, "model-exact", "exact", f"floats start here; bytes before: {flag}", shape=(4, 2), values=v)
