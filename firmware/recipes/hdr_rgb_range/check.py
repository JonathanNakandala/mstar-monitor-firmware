"""Inputs and verdict for the patch kit's comparison of single functions: the HDR input conversion 0x2b95e1(window, enable), stock against patched.

Only window on, format RGB, range limited may differ: stock's register writes must come first, unchanged, and the writes
added after them must turn on the input matrix with the limited-to-full diagonal (1196). No RAM word may end up
different (the YCbCr-path word is borrowed and put back)."""

CONVERT = 0x2B95E1
WINDOW = 0x4ED96C
CAVE = range(0x376800, 0x376A00)

# name: (enable, format, range, YCbCr-path word)
CASES = {
    "limited": (1, 0, 0, 1),
    "full-or-unstated": (1, 0, 1, 1),
    "ycbcr-limited": (1, 1, 0, 1),
    "ycbcr-full": (1, 1, 1, 1),
    "off-limited": (0, 0, 0, 1),
    "off-full": (0, 0, 1, 1),
}
# The banked scaler window, sub-bank 02: the input matrix on (80 bit 3, 56 = 0x0618) and the diagonal 1196 = 0x04ac.
EXPECTED = {
    "enable": (0xA0205F00, 8),
    "control-low": (0xA0205EAC, 0x18),
    "control-high": (0xA0205EAD, 0x06),
    **{f"diagonal-{i}-low": (0xA0205EB4 + 16 * i, 0xAC) for i in range(3)},
    **{f"diagonal-{i}-high": (0xA0205EB5 + 16 * i, 0x04) for i in range(3)},
}


def word(value):
    return value.to_bytes(4, "little").hex()


def vectors():
    return [
        {
            "name": name,
            "entry": CONVERT,
            "args": [0, enable],
            "mem": [
                {"addr": WINDOW + 0x2A, "hex": "01000100"},
                {"addr": WINDOW + 0x4C, "hex": word(yuv) + word(fmt) + word(rng)},
            ],
        }
        for name, (enable, fmt, rng, yuv) in CASES.items()
    ]


def registers(row):
    return [e for e in row["events"] if e[0] in ("MR", "MW")]


def judge(vecs, stock, patched):
    problems = []
    for v, x, y in zip(vecs, stock, patched):
        if v["name"] not in CASES:
            continue
        a, b = registers(x), registers(y)
        if bool(x["fault"]) or bool(y["fault"]):
            problems.append(f"{v['name']}: faulted")
        if v["name"] != "limited":
            if a != b:
                problems.append(f"{v['name']}: register accesses differ from stock")
            continue
        added = [e for e in b[len(a) :] if e[0] == "MW"]
        if b[: len(a)] != a or not added:
            problems.append("limited: stock's accesses are not an unchanged start, or nothing was added")
        last = {e[1]: e[3] for e in added}  # byte writes: ("MW", address, size, value)
        for name, (address, value) in EXPECTED.items():
            if last.get(address) != value:
                problems.append(f"limited: {name} at {address:#x} is {last.get(address)}, not {value}")
    return problems
