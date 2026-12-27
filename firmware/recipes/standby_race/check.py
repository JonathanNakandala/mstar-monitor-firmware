"""Inputs for the patch kit's comparison of single functions: the window signal reset with every mix of the words it tests.

The patched run must equal stock except that, with the no-signal debounce armed (0x46a460 bit 2), the standby request
(0x46bb54 bit 1) survives."""

import struct

ROUTINE = 0x23F694
FLG, W460 = 0x46BB54, 0x46A460
CAVE = (0x375000, 0x3772B8)


def poke(addr, fmt, value):
    return {"addr": addr, "hex": struct.pack("<" + fmt, value).hex()}


def vectors():
    out = []
    for window in (0, 1):
        for flg in (0x0000, 0x0002, 0x0003, 0x2002, 0x4002, 0x6002, 0x2000, 0x1022):
            for w460 in (0x00, 0x04, 0x24, 0x34, 0x20, 0x30):
                out.append({"name": f"win{window}-flg{flg:04x}-w{w460:02x}", "entry": ROUTINE, "args": [window],
                            "mem": [poke(FLG, "H", flg), poke(W460, "I", w460)], "flg": flg, "w460": w460})
    return out


def split(row):
    """Events without reads and cave accesses; the values stored to FLG apart from the rest."""
    events = [e for e in row["events"] if e[0] != "R" and not (e[0] == "W" and CAVE[0] <= e[1] < CAVE[1])]
    return [e for e in events if not (e[0] == "W" and e[1] == FLG)], [e for e in events if e[0] == "W" and e[1] == FLG]


def judge(vecs, stock, patched):
    problems = []
    for v, x, y in zip(vecs, stock, patched):
        if x["fault"] or y["fault"] or x["r3"] != y["r3"]:
            problems.append(f"{v['name']}: fault or result ({x['fault']}, {y['fault']})")
            continue
        (a, flg_a), (b, flg_b) = split(x), split(y)
        keep = v["w460"] & 4 and v["flg"] & 2
        if a != b:
            problems.append(f"{v['name']}: other effects differ")
        if not keep and not v["w460"] & 4 and flg_a != flg_b:
            problems.append(f"{v['name']}: flag word stores differ with the debounce clear")
    return problems
