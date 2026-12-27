"""Inputs for the patch kit's comparison of single functions: the frame sync routine where it can run without the register gaps prove.py fills.

The stored mode equals the requested one, so the routine returns after its rate test. Within the limit the patched run must
equal stock. prove.py covers the calls that program the hardware."""

import struct

ROUTINE = 0x2233EE
WIN, INP = 0x487D0C, 0x3BEF14  # record of window 1, signal record of input 0
# name: (mode, line period, vertical total, input height); every one must behave as stock
SAME = {
    f"mode{mode}-{name}": (mode, period, vtotal, 2160)
    for mode in (5, 8, 9)
    for name, period, vtotal in (("60", 90, 2222), ("50", 108, 2222), ("24", 225, 2222))
    if (mode, name) != (8, "24")  # FreeSync below 49 Hz is changed
}


def poke(addr, fmt, value):
    return {"addr": addr, "hex": struct.pack("<" + fmt, value).hex()}


def vectors():
    out = []
    for name, (mode, period, vtotal, height) in SAME.items():
        mem = [poke(WIN + 8, "I", 2), poke(WIN + 0xC, "B", 1), poke(WIN + 0xD, "B", mode), poke(WIN + 0x1D, "B", 0),
               poke(WIN + 0x26, "H", height), poke(INP + 0x1C, "B", 0), poke(INP + 0x1E, "H", period), poke(INP + 0x20, "H", vtotal)]
        out.append({"name": name, "entry": ROUTINE, "args": [mode, 1], "mem": mem})
    return out


def judge(vecs, stock, patched):
    problems = []
    for v, x, y in zip(vecs, stock, patched):
        if v["name"] not in SAME:
            continue
        a, b = ([e for e in row["events"] if e[0] != "R" and not (e[0] == "W" and 0x375000 <= e[1] < 0x3772B8)] for row in (x, y))
        if a != b or x["r3"] != y["r3"] or x["fault"] or y["fault"]:
            problems.append(f"{v['name']}: differs from stock or faults ({x['fault']}, {y['fault']})")
    return problems
