"""Inputs and verdict for the patch kit's comparison of single functions: the DDC parser and the F0/F1 handler, stock against patched.

A frame the bundle refuses must return 0 from the patched function with no register access, RAM store or call. Every other
frame must give the same register accesses, RAM stores outside the patch, calls, result and fault as stock."""

PARSER, VENDOR = 0x2781D2, 0x20C0BE
BUFFER = 0x4878E2
CAVE = range(0x375000, 0x3772B8)

# name: (declared length or None for len(payload), payload, refused). The bytes after the frame are what an earlier,
# longer message would have left behind, so a short frame has operands to pick up.
PARSER_CASES = {
    "get-10": (None, "0110", False),
    "get-unsupported": (None, "0103", False),
    "set-brightness": (None, "03100032", False),
    "set-contrast": (None, "0312002d", False),
    "set-one-extra-byte": (None, "0310003200", False),
    "caps-0": (None, "f30000", False),
    "caps-32": (None, "f30020", False),
    "timing": (None, "07", False),
    "unknown-opcode": (None, "aa55", False),
    "empty": (0, "01", True),
    "get-no-code": (None, "01", True),
    "set-no-operand": (None, "03", True),
    "set-code-only": (None, "0310", True),
    "set-one-value-byte": (None, "031000", True),
    "caps-no-offset": (None, "f3", True),
    "caps-one-offset-byte": (None, "f300", True),
    "dell-get": (None, "c60010", False),
    "dell-get-no-code": (None, "c600", True),
    "dell-set-no-value": (None, "c80014", True),
    "c0-no-sub": (None, "c0", True),
    "f1-no-sub": (None, "f1", True),
    # No accepted F0/F1 frame here: it would run through both wraps, which the vector checker cannot compare (f1 cases below
    # cover the handler; the serve scenarios cover the whole path).
    "f0-30-write-short": (None, "f030000400001122", True),
    "f0-40-write-short": (None, "f04001", True),
    "cc-37-read": (None, "cc3700", False),
    "cc-37-no-data": (None, "cc37", True),
    "cc-37-write-no-value": (None, "cc3701", True),
    "cc-39-no-address": (None, "cc39", True),
    "cc-84-no-data": (None, "cc84", True),
    "cc-a2-no-address": (None, "cca2", True),
    "cc-d0-no-value": (None, "ccd001", True),
    "cc-a4-no-block": (None, "cca4", True),
    "cc-no-sub": (None, "cc", True),
}
# name: (type, sub-code, refused, stock must be seen to act)
VENDOR_CASES = {
    "f1-02": (0xF1, 0x02, True, False),
    "f1-04": (0xF1, 0x04, True, True),
    "f1-08": (0xF1, 0x08, True, True),
    "f0-02": (0xF0, 0x02, False, False),
    "f0-04": (0xF0, 0x04, False, False),
    "f0-08": (0xF0, 0x08, False, False),
    "f1-10": (0xF1, 0x10, False, False),
    "f1-30": (0xF1, 0x30, False, False),
    "f1-40": (0xF1, 0x40, False, False),
    "f1-75": (0xF1, 0x75, False, False),
}
STALE = bytes([0x55] * 24)


D0_MAX, FIXED_DUTY = 0x64, 0x3BEA7C
# Set VCP codes and the maximum above which the bundle ignores the request; 0x14 (not judged) stays as stock.
SET_MAX = {0x10: 100, 0x12: 100, 0x16: 100, 0x18: 100, 0x1A: 100, 0x6C: 255, 0x6E: 255, 0x70: 255, 0x0C: 2}
for _code, _max in SET_MAX.items():
    for _value in (_max + 1, 0x100, 0x100 + _max, 0x8000, 0xFFFF):
        PARSER_CASES[f"set-{_code:02x}-over-{_value:04x}"] = (None, f"03{_code:02x}{_value:04x}", True)
    for _value in (1, _max):
        PARSER_CASES[f"set-{_code:02x}-in-{_value:04x}"] = (None, f"03{_code:02x}{_value:04x}", False)
PARSER_CASES["set-14-wide"] = (None, "03140105", False)
# CC D0: every level of mode 01, and other modes with a level byte above the maximum (must not be touched).
D0_CASES = {f"cc-d0-01-{x:02x}": f"ccd001{x:02x}" for x in range(256)}
D0_CASES |= {f"cc-d0-{m:02x}-ff": f"ccd0{m:02x}ff" for m in (0x00, 0x02, 0xFF)}


def frame(declared, payload: bytes) -> bytes:
    head = bytes([0x80 | (len(payload) if declared is None else declared)])
    ck = 0x6E ^ 0x51
    for b in head + payload:
        ck ^= b
    return head + payload + bytes([ck]) + STALE


def vectors():
    out = []
    for name, (declared, payload, _) in PARSER_CASES.items():
        out.append({"name": name, "entry": PARSER, "args": [0],
                    "mem": [{"addr": BUFFER, "hex": frame(declared, bytes.fromhex(payload)).hex()}]})
    for name, payload in D0_CASES.items():
        out.append({"name": name, "entry": PARSER, "args": [0],
                    "mem": [{"addr": BUFFER, "hex": frame(None, bytes.fromhex(payload)).hex()}]})
    for name, (kind, sub, _, _) in VENDOR_CASES.items():
        out.append({"name": name, "entry": VENDOR, "args": [kind, 0],
                    "mem": [{"addr": BUFFER, "hex": frame(None, bytes([kind, sub, 0, 0])).hex()}]})
    return out


def duty_stores(row):
    """The values the run stored in the fixed LED duty word."""
    return [e[2:] for e in row["events"] if e[0] == "W" and e[1] == FIXED_DUTY]


def judge_d0(vecs, stock, patched):
    """Level <= 0x64 and other modes: as stock. Above it: as stock does for 0x64, plus our one store into the frame."""
    rows = {v["name"]: (x, y) for v, x, y in zip(vecs, stock, patched) if v["name"] in D0_CASES}
    if len(rows) != len(D0_CASES):
        return [f"CC D0: {len(rows)} of {len(D0_CASES)} cases ran"]
    at_max = rows[f"cc-d0-01-{D0_MAX:02x}"][0]
    problems = []
    for name, (x, y) in rows.items():
        over = name.startswith("cc-d0-01-") and int(name[-2:], 16) > D0_MAX
        a, b = seen(at_max if over else x), seen(y)
        if over:
            own = [e for e in b["RAM stores"] if e[1] == BUFFER + 4]
            b["RAM stores"] = [e for e in b["RAM stores"] if e not in own]
            a["RAM stores"] = [e for e in a["RAM stores"] if e[1] != BUFFER + 4]
            if len(own) != 1:
                problems.append(f"{name}: {len(own)} stores into the level byte, expected one")
            if not duty_stores(x) or duty_stores(x) == duty_stores(y):
                problems.append(f"{name}: stock does not store more than 0x64 does, the case shows nothing")
        bad = [k for k in a if a[k] != b[k]] + [k for k in ("r3", "fault") if x[k] != y[k]]
        if bad:
            problems.append(f"{name}: differs in {', '.join(bad)}")
    return problems


def seen(row):
    ev = [e for e in row["events"] if not (e[0] in ("W", "R") and e[1] in CAVE)]
    return {"register accesses": [e for e in ev if e[0] in ("MR", "MW")], "RAM stores": [e for e in ev if e[0] == "W"],
            "calls out": [e for e in ev if e[0] in ("C", "C?")]}


def judge(vecs, stock, patched):
    problems = judge_d0(vecs, stock, patched)
    refused = {n: c[2] for n, c in PARSER_CASES.items()} | {n: c[2] for n, c in VENDOR_CASES.items()}
    acts = {n for n, c in PARSER_CASES.items() if c[2]} | {n for n, c in VENDOR_CASES.items() if c[3]}
    for v, x, y in zip(vecs, stock, patched):
        name = v["name"]
        if name not in refused:
            continue
        a, b = seen(x), seen(y)
        if not refused[name]:
            if x["fault"] and y["fault"] and "no return" in x["fault"] and "no return" in y["fault"]:
                # both stop at the step limit (the F0 04 save waits on an EEPROM that never answers), the patched one a
                # few stock instructions earlier: compare what both got to
                n = {k: min(len(a[k]), len(b[k])) for k in a}
                if any(abs(len(a[k]) - len(b[k])) > 4 for k in a):
                    problems.append(f"{name}: the runs cut at the step limit are too far apart to compare")
                a, b = ({k: s[k][:n[k]] for k in n} for s in (a, b))
            bad = [k for k in a if a[k] != b[k]] + [k for k in ("r3", "fault") if bool(x[k]) != bool(y[k])]
            if not x["fault"] and x["r3"] != y["r3"]:
                bad.append("result")
            if bad:
                problems.append(f"{name}: differs from stock in {', '.join(bad)}")
            continue
        left = [k for k in b if b[k]]
        if y["r3"] != 0 or y["fault"] or left:
            problems.append(f"{name}: not refused (r3 {y['r3']:#x}, fault {y['fault']}, {', '.join(left)})")
        if name in acts and not (x["r3"] or x["fault"] or any(a.values())):
            problems.append(f"{name}: stock does nothing either, the case shows nothing")
    return problems
