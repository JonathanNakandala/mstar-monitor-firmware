"""Inputs for the patch kit's comparison of single functions: the window mode callback on window 0 with a 1920x1080 rectangle. Interlaced mode entries must give the
full rectangle (stock: inset), progressive entries of 1080 lines must be as stock. recipe.json covers the colour formats."""

CALLBACK, WINDOW0_PORT, RECORDS = 0x262DC9, 0x4ED96C + 0x28, 0x3BEF14
SIGNAL, FLAG, OUT = 0x375100, 0x375140, 0x375160
CHANGED = {"480i": (63, 0x10), "576i": (64, 0x10), "1080i50": (70, 0x10), "1080i60": (71, 0x10)}
SAME = {"1080p50": (72, 0), "1080p60": (90, 0)}
FULL = (0, 0, 1920, 1080)


def vectors():
    out = []
    for name, (mode, scan) in (CHANGED | SAME).items():
        mem = [{"addr": a, "hex": h} for a, h in (
            (WINDOW0_PORT, "00"), (RECORDS + 0x1C, f"{scan:02x}"), (RECORDS + 0x24, f"{mode:02x}"), (OUT, "00" * 8))]
        out.append({"name": name, "entry": CALLBACK, "args": [0, SIGNAL, 0, 1920 | 1080 << 16, FLAG, OUT], "mem": mem})
    return out


def rect(row):
    """The last value stored to each halfword of the output rectangle."""
    last = {}
    for e in row["events"]:
        if e[0] == "W" and OUT <= e[1] < OUT + 8:
            last[e[1]] = e[2:]
    return last


def judge(vecs, stock, patched):
    problems = []
    for v, x, y in zip(vecs, stock, patched):
        if x["fault"] or y["fault"]:
            problems.append(f"{v['name']}: fault ({x['fault']}, {y['fault']})")
        elif (v["name"] in SAME) != (rect(x) == rect(y)):
            problems.append(f"{v['name']}: stock {rect(x)}, patched {rect(y)}")
    return problems
