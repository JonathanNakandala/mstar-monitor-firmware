"""Inputs and verdict for the patch kit's comparison of single functions: the hooked DDC handler, stock against patched.

From this state the handler does not act on the message, so these only show that the hook changes no register access;
what Get and Set VCP EB do is judged by verify.py."""

HANDLER, DDC_BUFFER = 0x2105E1, 0x4878E2

DDC = {"set-on": "03eb0001", "set-off": "03eb0000", "set-short": "03eb00", "set-other": "03030001", "get-eb": "01eb",
       "get-10": "0110"}


def frame(payload: bytes) -> bytes:
    head = bytes([0x80 | len(payload)])
    ck = 0x6E ^ 0x51
    for b in head + payload:
        ck ^= b
    return head + payload + bytes([ck]) + bytes(24)


def vectors():
    return [{"name": f"ddc:{n}", "entry": HANDLER, "args": [0],
             "mem": [{"addr": DDC_BUFFER, "hex": frame(bytes.fromhex(p)).hex()}]} for n, p in DDC.items()]


def judge(vecs, stock, patched):
    problems = []
    for v, x, y in zip(vecs, stock, patched):
        for kind in ("MR", "MW"):
            if [e for e in x["events"] if e[0] == kind] != [e for e in y["events"] if e[0] == kind]:
                problems.append(f"{v['name']}: register accesses differ")
    return problems
