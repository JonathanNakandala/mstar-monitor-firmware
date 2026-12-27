"""Inputs and verdict for the patch kit's comparison of single functions: the stock request-complete handler, stock against patched.

For every message that is not a Get or Set of E6 the register accesses and the RAM stores outside the patch must be the
stock ones; for a Get of E6 only the reply buffer may differ. Sets of E6 are judged by the emulator scenarios."""

HANDLER = 0x2105E1
BUFFER = 0x4878E2
CAVE = range(0x376600, 0x376800)

SAME = {
    "get-10": "0110",
    "get-unlisted": "0103",
    "get-e4": "01e4",
    "set-unlisted": "03030001",
    "caps": "f30000",
    "set-e6-short": "03e6",
}
OURS = {"get-e6": "01e6"}


def frame(payload: bytes) -> bytes:
    head = bytes([0x80 | len(payload)])
    ck = 0x6E ^ 0x51
    for b in head + payload:
        ck ^= b
    return head + payload + bytes([ck]) + bytes(24)


def vectors():
    return [
        {
            "name": n,
            "entry": HANDLER,
            "args": [0],
            "mem": [{"addr": BUFFER, "hex": frame(bytes.fromhex(p)).hex()}],
        }
        for n, p in {**SAME, **OURS}.items()
    ]


def seen(row):
    ev = [
        e
        for e in row["events"]
        if not (e[0] in ("W", "R") and (e[1] in CAVE or BUFFER <= e[1] < BUFFER + 0x40))
    ]
    return {
        "register accesses": [e for e in ev if e[0] in ("MR", "MW")],
        "RAM stores": [e for e in ev if e[0] == "W"],
    }


def judge(vecs, stock, patched):
    problems = []
    for v, x, y in zip(vecs, stock, patched):
        name = v["name"]
        if name not in SAME and name not in OURS:
            continue
        a, b = seen(x), seen(y)
        bad = [k for k in a if a[k] != b[k]]
        if bool(x["fault"]) != bool(y["fault"]):
            bad.append("fault")
        if bad:
            problems.append(f"{name}: differs from stock in {', '.join(bad)}")
    return problems
