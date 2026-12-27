"""Inputs and verdict for the patch kit's comparison of single functions: every hooked stock function, stock against patched.

With the setting at 0, and for every input a mode does not cover, the patched functions must do what stock does. The roll-off
is compared with a float model of ITU-R BT.2390 section 5.4 written here, the clip mode with stock's own output at 1200 nit,
the HLG mode with hlg_decode's judgement."""

import importlib.util
import struct
from pathlib import Path

_spec = importlib.util.spec_from_file_location("hlg_check", Path(__file__).resolve().parent.parent / "hlg_decode/check.py")
hlg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hlg)

BUILD, SANITISE, EDID_LOAD, HANDLER = 0x2B733A, 0x2B4CAD, 0x216925, 0x2105E1
SCRATCH = 0x579800
EOTF, MASTER, MAXCLL, CLIP, CHOICE = 0x4736CB, 0x4736DE, 0x4736E2, 0x4006B0, 0x533540
DDC_BUFFER = 0x4878E2
FULL, REF = 0xFFF00000, 1200
ROOT = Path(__file__).resolve().parents[3]
# Dell's program, unpacked by patch.py from your dump or from the update file
APP = next((p for p in (ROOT / ".mstarfw/patchkit" / n for n in ("app.bin", "from-update/app.bin")) if p.is_file()), ROOT / ".mstarfw/patchkit/app.bin")
_spec = importlib.util.spec_from_file_location("tone_tables", Path(__file__).with_name("tables.py"))
tables = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tables)

# name: (choice, EOTF, mastering peak, MaxCLL, Vivid clip on)
BUILDS = {
    "off-4000": (0, 2, 4000, 4000, 1),
    "off-hlg": (0, 3, 1000, 10000, 1),
    "rolloff-normal": (1, 2, 4000, 4000, 0),
    "clip-normal": (2, 2, 4000, 4000, 0),
    "rolloff-sdr": (1, 0, 4000, 4000, 1),
    "clip-4000": (2, 2, 4000, 4000, 1),
    "clip-1000": (2, 2, 1000, 1000, 1),
    "hlg-off-rolloff": (1, 3, 1000, 10000, 1),
    **{f"rolloff-{m}-{c}": (1, 2, m, c, 1) for m, c in (
        (4000, 4000), (4000, 1500), (4000, 0), (4000, 800), (4000, 65535), (10000, 10000), (10000, 2000), (2000, 4000),
        (1200, 1200), (1000, 1000), (1000, 10000), (65535, 0), (65535, 65535), (0, 0), (0, 2000), (1201, 0))},
    "hlg-on": (0x10, 3, 1000, 10000, 1),
    "hlg-on-rolloff-pq": (0x11, 2, 4000, 4000, 1),
}


def pq_code_position(nits):
    """Signal position (0 to 1) of a luminance as the stock helper rounds it to a 10-bit code (0x2b6c1b)."""
    code = tables.nits_to_pq_code(APP.read_bytes(), nits)
    return code * 0xFF00 // 0x3FF / 0xFF00


def source_peak(master, cll):
    ok = 100 <= master <= 10000
    if 100 <= cll < 10000:
        return min(master, cll) if ok else cll
    return master if ok else REF


def pq_nits(e):
    m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
    p = max(e, 0) ** (1 / m2)
    return 10000 * (max(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1)


def bt2390(e, lw, lmax):
    """EETF of BT.2390 section 5.4 on PQ signal values, mastering black and target black 0."""
    e1, top = min(e / lw, 1.0), lmax / lw
    ks = 1.5 * top - 0.5
    if e1 <= ks:
        return e1 * lw
    t = (e1 - ks) / (1 - ks)
    p = (2 * t**3 - 3 * t**2 + 1) * ks + (t**3 - 2 * t**2 + t) * (1 - ks) + (-2 * t**3 + 3 * t**2) * top
    return p * lw


def positions():
    app = APP.read_bytes()
    ends = struct.unpack_from("<17I", app, 0x36D5F4 - 0x203800)
    counts = struct.unpack_from("<16I", app, 0x36D638 - 0x203800)
    out, pos = [], 0
    for s, n in enumerate(counts):
        step = (ends[s + 1] - ends[s] + (n >> 1)) // n
        for _ in range(n):
            out.append(min(pos, 0xFF00) / 0xFF00)
            pos += step
    return out


def state(choice, advertised=0):
    """The patch's own RAM: magic word, choice, advertised."""
    return struct.pack("<IBB", 0x48445431, choice, advertised)


def build_mem(choice, eotf, master, cll, on, clip=None):
    clip = clip or (max(master, REF) if on else 10000)
    return [(CHOICE, state(choice)), (EOTF, bytes([eotf])), (MASTER, struct.pack("<H", master)),
            (MAXCLL, struct.pack("<H", cll)), (CLIP, struct.pack("<BBHH", on, 0, min(clip, 10000), min(clip, 10000))),
            (SCRATCH, bytes(2052))]


def vector(name, entry, args, mem=()):
    return {"name": name, "entry": entry, "args": args, "mem": [{"addr": a, "hex": b.hex()} for a, b in mem]}


def edid(eotf, tag=0x02):
    """A base block (unused by the hook) and a CTA extension with an audio block and the HDR static metadata block."""
    body = bytes([0x23, 0x09, 0x07, 0x07, 0xE6, 0x06, eotf, 0x01, 0x8B, 0x60, 0x11])
    ext = bytearray(128)
    ext[:4] = bytes([tag, 0x03, 4 + len(body), 0x70])
    ext[4:4 + len(body)] = body
    ext[127] = -sum(ext) & 0xFF
    return bytes(128) + bytes(ext)


# name: (choice, we advertised before, EOTF byte in the buffer, block count, EOTF byte expected)
EDIDS = {
    "off": (0, 0, 0x07, 2, 0x07),
    "off-foreign-bit": (0, 0, 0x0F, 2, 0x0F),
    "tone-only": (1, 0, 0x07, 2, 0x07),
    "hlg": (0x10, 0, 0x07, 2, 0x0F),
    "hlg-again": (0x10, 1, 0x0F, 4, 0x0F),
    "hlg-removed": (0, 1, 0x0F, 2, 0x07),
    "one-block": (0x10, 0, 0x07, 1, 0x07),
}

# name: (setting, payload). From this state the handler does not act on the message, so these only show that the hook
# changes no register access; what Get and Set do is judged by the scenarios of recipe.json.
DDC = {
    "set-1": (0, "03ef0001"), "set-short": (1, "03ef00"), "set-other": (1, "03030001"),
    "get-ef": (0x11, "01ef"), "get-10": (1, "0110"), "get-ee": (1, "01ee"), "caps": (1, "f30000"),
}


def frame(payload: bytes) -> bytes:
    head = bytes([0x80 | len(payload)])
    ck = 0x6E ^ 0x51
    for b in head + payload:
        ck ^= b
    return head + payload + bytes([ck]) + bytes(24)


def vectors():
    out = [vector(f"build:{n}", BUILD, [SCRATCH], build_mem(*v)) for n, v in BUILDS.items()]
    out.append(vector("ref:1200", BUILD, [SCRATCH], build_mem(0, 2, 1000, 1000, 1)))
    for k, r in enumerate(hlg.SAN_CASES):
        for choice in (0, 0x10):
            out.append(vector(f"san:{choice}:{k}", SANITISE, [SCRATCH], [(CHOICE, state(choice)), (SCRATCH, r)]))
    for n, (choice, before, eotf, blocks, _) in EDIDS.items():
        out.append(vector(f"edid:{n}", EDID_LOAD, [1, blocks, SCRATCH], [(CHOICE, state(choice, before)), (SCRATCH, edid(eotf))]))
    out += [vector(f"ddc:{n}", HANDLER, [0], [(CHOICE, state(c)), (DDC_BUFFER, frame(bytes.fromhex(p)))])
            for n, (c, p) in DDC.items()]
    return out


def lut_of(row):
    return struct.unpack("<513I", hlg.written(row, SCRATCH, 2052, bytes(2052)))


def judge_build(name, x, y, rows, problems):
    choice, eotf, master, cll, on = BUILDS[name]
    a, b = lut_of(x), lut_of(y)
    mode = choice & 3
    if eotf == 3 and choice & 0x10:
        top = b[511] / FULL * 1174.4
        if a == b or not 995 <= top <= 1003:
            problems.append(f"build:{name}: not the HLG curve (top {top:.1f} nit)")
        return
    ref = lut_of(rows["ref:1200"][0])
    source = source_peak(master, cll)
    if eotf != 2 or not mode or not on:
        want = a
    elif mode == 2 or source <= REF:
        want = ref
    else:
        want = None
    if want is not None:
        if b != want:
            problems.append(f"build:{name}: LUT differs from the {'stock' if want is a else 'stock 1200 nit'} one")
        return
    lmax, lw = pq_code_position(REF), pq_code_position(source)
    xs = positions()
    full = pq_nits(lmax)
    worst = 0.0
    for i in range(512):
        want_nits = min(pq_nits(bt2390(xs[i], lw, lmax)), full)
        got = b[i] / FULL * full
        if want_nits >= 1:
            worst = max(worst, abs(got / want_nits - 1))
        if i and b[i] < b[i - 1]:
            problems.append(f"build:{name}: not monotonic at {i}")
            break
        if xs[i] < 0.6 and b[i] != ref[i]:
            problems.append(f"build:{name}: entry {i} below the knee differs from stock at 1200 nit")
            break
    if worst > 0.005:
        problems.append(f"build:{name}: {100 * worst:.2f} % from BT.2390")
    if not FULL * 0.998 <= b[511] <= 0xFFFF0000 or b[512] != (b[511] - b[510]) & 0xFFFFFFFF:
        problems.append(f"build:{name}: top entry {b[511]:#x} or step word wrong")
    # the Vivid clip and normalisation the stock builder reads must be left as they were
    if any(e[0] == "W" and CLIP <= e[1] < CLIP + 6 for e in y["events"]):
        problems.append(f"build:{name}: writes the builder's clip words")


def judge(vecs, stock, patched):
    rows = {v["name"]: (x, y) for v, x, y in zip(vecs, stock, patched)}
    problems = []
    for name in BUILDS:
        x, y = rows[f"build:{name}"]
        judge_build(name, x, y, rows, problems)
    for k, start in enumerate(hlg.SAN_CASES):
        for choice in (0, 0x10):
            x, y = rows[f"san:{choice}:{k}"]
            a, b = (hlg.written(r, SCRATCH, 32, start) for r in (x, y))
            if choice and start[3] == 3:
                if not (b[3] == 3 and y["r3"] == 1 and struct.unpack_from("<4H", b, 0x16) == (1000, 0, 10000, 0)):
                    problems.append(f"san:{choice}:{k}: HLG record {b.hex()}")
            elif any(a[i] != b[i] for i in range(30) if i != 5) or x["r3"] != y["r3"]:
                problems.append(f"san:{choice}:{k}: differs from stock")
    for name, (_, _, eotf, blocks, expect) in EDIDS.items():
        x, y = rows[f"edid:{name}"]
        buf = hlg.written(y, SCRATCH, 256, edid(eotf))
        if buf != edid(expect):
            problems.append(f"edid:{name}: buffer {buf[128:144].hex()} sum byte {buf[255]:#x}")
        same = [e for e in x["events"] if e[0] in ("MR", "MW")] == [e for e in y["events"] if e[0] in ("MR", "MW")]
        if same != (eotf == expect):
            problems.append(f"edid:{name}: register accesses {'equal' if same else 'differ'}")
    for name, (_, payload) in DDC.items():
        x, y = rows[f"ddc:{name}"]
        for kind in ("MR", "MW"):
            if [e for e in x["events"] if e[0] == kind] != [e for e in y["events"] if e[0] == kind]:
                problems.append(f"ddc:{name}: register accesses differ")
    return problems
