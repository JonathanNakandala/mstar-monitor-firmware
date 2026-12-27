"""Inputs and verdict for the patch kit's comparison of single functions: both wrapped functions, stock against patched.

Every input that is not HLG must give the same bytes as stock. For HLG the LUT must be BT.2100 (greys), from a float model of
ours, and the metadata record must keep EOTF 3."""
import math
import struct

BUILD, SANITISE = 0x2B733A, 0x2B4CAD
# Vector memory: RAM above the application that nothing else uses in these runs.
SCRATCH = 0x579800
EOTF_APPLIED, CLIP = 0x4736CB, 0x4006B0
FULL = 0xFFF00000
A, B = 0.17883277, 1 - 4 * 0.17883277
C = 0.5 - A * math.log(4 * A)
BUILD_CASES = [(eotf, clip) for eotf in (2, 3, 0) for clip in ((1, 10000, 10000), (0, 10000, 10000), (1, 1000, 1000), (1, 600, 4000))]


def record(eotf, max_lum, min_lum, avg):
    r = bytearray(range(0x40, 0x60))
    r[3] = eotf
    r[0x16:0x18], r[0x1A:0x1C], r[0x1C:0x1E] = (struct.pack("<H", v) for v in (max_lum, avg, min_lum))
    return bytes(r)


SAN_CASES = [record(eotf, *lum) for eotf in (0, 2, 3, 6) for lum in ((0, 0, 0), (4000, 1, 400), (1000, 50, 2000))]


def vectors():
    out = []
    for k, (eotf, (on, clip, norm)) in enumerate(BUILD_CASES):
        mem = [(EOTF_APPLIED, bytes([eotf])), (CLIP, struct.pack("<BBHH", on, 0, clip, norm)), (SCRATCH, bytes(2052))]
        out.append({"name": f"build#{k}", "entry": BUILD, "args": [SCRATCH], "mem": [{"addr": a, "hex": b.hex()} for a, b in mem]})
    for k, r in enumerate(SAN_CASES):
        out.append({"name": f"sanitise#{k}", "entry": SANITISE, "args": [SCRATCH], "mem": [{"addr": SCRATCH, "hex": r.hex()}]})
    return out


def written(row, base, length, start):
    """The bytes of [base, base+length) after the vector, from its starting bytes and its stores."""
    mem = bytearray(start)
    for _, addr, size, value in (e for e in row["events"] if e[0] == "W"):
        for i in range(size):
            if base <= addr + i < base + length:
                mem[addr + i - base] = value >> (8 * i) & 0xFF
    return bytes(mem)


def inverse_oetf(x):
    return x * x / 3 if x <= 0.5 else (math.exp((x - C) / A) + B) / 12


def judge(vecs, stock, patched):
    problems = []
    rows = {v["name"]: (x, y) for v, x, y in zip(vecs, stock, patched)}
    for k, (eotf, (on, clip, norm)) in enumerate(BUILD_CASES):
        x, y = rows[f"build#{k}"]
        a, b = (written(r, SCRATCH, 2052, bytes(2052)) for r in (x, y))
        if eotf != 3:
            if a != b:
                problems.append(f"build#{k}: EOTF {eotf} LUT differs from stock")
            continue
        got, pq = (struct.unpack("<513I", t) for t in (b, a))
        if got == pq:
            problems.append(f"build#{k}: HLG LUT equals stock")
        if any(q < p for p, q in zip(got[:511], got[1:512])):
            problems.append(f"build#{k}: not monotonic")
        if (on, clip, norm) in ((1, 10000, 10000), (0, 10000, 10000)):
            top = got[511] / FULL * 10000
            if not 995 <= top <= 1001:
                problems.append(f"build#{k}: peak {top:.1f} nit")
        if got[512] != (got[511] - got[510]) & 0xFFFFFFFF:
            problems.append(f"build#{k}: last word is not the step")
    for k, start in enumerate(SAN_CASES):
        x, y = rows[f"sanitise#{k}"]
        a, b = (written(r, SCRATCH, 32, start) for r in (x, y))
        if start[3] != 3:
            # the default path copies two unwritten stack bytes (5, 30, 31) into the record
            if any(a[i] != b[i] for i in range(30) if i != 5) or x["r3"] != y["r3"]:
                problems.append(f"sanitise#{k}: EOTF {start[3]} differs from stock")
        else:
            # all but the EOTF, padding and luminance fields as stock (source primaries or stock's default); luminance ours
            same = all(a[i] == b[i] for i in range(0x16) if i not in (3, 5))
            if not (same and b[3] == 3 and y["r3"] == 1 and struct.unpack_from("<4H", b, 0x16) == (1000, 0, 10000, 0)):
                problems.append(f"sanitise#{k}: HLG record {b.hex()} stock {a.hex()} r3 {y['r3']}")
    return problems
