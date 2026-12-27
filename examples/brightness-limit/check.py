"""Inputs for the patch kit and how to judge them: the message function, stock against fixed.

A brightness above 100 must do nothing at all. Every other message must do exactly what it does in the stock firmware."""

FUNCTION, MESSAGE = 0x2781D2, 0x4878E2  # the messages of the inputs lie 0x40 bytes apart
CAVE = range(0x375000, 0x3772B8)  # the unused space that the new code is put in

# name: (input, message without length and checksum, is it to be ignored?)
CASES = {f"brightness {v}": (0, f"0310{v:04x}", False) for v in range(101)}
CASES |= {f"brightness {v}": (0, f"0310{v:04x}", True) for v in (101, 150, 255, 256, 257, 300, 356, 0x8000, 0xFFFF)}
CASES |= {
    "brightness 256, second input": (1, "03100100", True),
    "brightness 50, second input": (1, "03100032", False),
    "ask for brightness": (0, "0110", False),
    "contrast 300": (0, "0312012c", False),  # the same fault, not repaired here
    "volume 300": (0, "0362012c", False),  # a setting that this monitor does not have
    "list of codes": (0, "f30000", False),
}


def message(payload):
    out = bytes([0x80 | len(payload)]) + payload
    check = 0x6E ^ 0x51  # the two addresses in front count too
    for byte in out:
        check ^= byte
    return out + bytes([check])


def vectors():
    return [{"name": name, "entry": FUNCTION, "args": [number],
             "mem": [{"addr": MESSAGE + number * 0x40, "hex": message(bytes.fromhex(payload)).hex()}]}
            for name, (number, payload, _) in CASES.items()]


def effects(row):
    """What the run did outside the new code: register accesses (MR, MW), stores (W) and calls (C, C?)."""
    return [e for e in row["events"] if e[0] in ("MR", "MW", "W", "C", "C?") and not (e[0] == "W" and e[1] in CAVE)]


def judge(vecs, stock, fixed):
    problems = []
    for vector, old, new in zip(vecs, stock, fixed, strict=True):
        name = vector["name"]
        if CASES[name][2]:
            if new["r3"] or new["fault"] or effects(new):
                problems.append(f"{name}: not ignored")
            if not effects(old):
                problems.append(f"{name}: stock ignores it too, so this case shows nothing")
        elif (old["r3"], old["fault"], effects(old)) != (new["r3"], new["fault"], effects(new)):
            problems.append(f"{name}: not the same as stock")
    return problems
