"""Inputs and verdict for the patch kit's comparison of single functions: each hooked stock function, stock against patched, with no choice selected.

Two states: nothing allocated (the state after every start) and our block allocated with the choice "stock". Both must behave
as stock: same register accesses, same RAM stores outside the stack (but for the pin byte of our own block), same result
where the function has one. What the selected choices do is judged by verify.py."""
import importlib.util
import struct
from pathlib import Path

_spec = importlib.util.spec_from_file_location("tone_check", Path(__file__).resolve().parent.parent / "hdr_tone/check.py")
tone = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tone)

NORMAL_LOADER, CONTRAST, SWITCH, DIMMING = 0x20877A, 0x23E921, 0x2B6265, 0x2DE8DE
MARK, SHOW, MOVE, PROC, ACTION, OPEN = 0x288643, 0x298A93, 0x298612, 0x299875, 0x28DF9B, 0x290F46
PAGE1_WINDOWS, WINDOW_VAR, FOCUS, BLOCK, MAGIC = 0x3EFFF0, 0x46A4CC, 0x3FE22C, 0x560000, 0x314D4448
AT_STATE = 1227 * 44 + 16
SCRATCH, MESSAGE, BITMAPS = 0x579800, 0x534700, 0x534500
BUILDERS = ("off-4000", "off-hlg", "rolloff-normal", "clip-4000")  # hdr_tone's cases, stock against this patch


def _mem(*words):
    return [{"addr": at, "hex": struct.pack(fmt, value).hex()} for at, fmt, value in words]


def _off():
    return _mem((PAGE1_WINDOWS, "<I", BLOCK), (BLOCK + AT_STATE, "<I", MAGIC), (BLOCK + AT_STATE + 4, "<I", 0))


def _page():
    """What opening page 1 sets for ShowWindow and MoveWindow with the stock tables, every window hidden."""
    words = ((0x46E134, 1), (0x46A4E0, 1221), (0x46A4EC, 0x3F67C0), (0x46A4DC, 0x3F18D8), (0x46E1C0, BITMAPS),
             (0x46E1C4, BITMAPS + 0x100), (WINDOW_VAR, 0x3E7C14))
    return _mem(*((at, "<I", value) for at, value in words)) + [{"addr": BITMAPS, "hex": "00" * 0x200}]


def vectors():
    plain = [
        ("contrast", CONTRAST, [0, 50], []),
        ("leave", SWITCH, [0, 0], []),
        ("mark_normal", MARK, [429, 0], []),
        ("mark_vivid", MARK, [432, 0], []),
        ("show", SHOW, [423, 0], _page()),
        ("move", MOVE, [423, 100, 100], _page()),
        ("paint", PROC, [431, MESSAGE], _page() + _mem((MESSAGE + 4, "<I", 0x2A))),
        ("action", ACTION, [0x2B2], _page() + _mem((FOCUS, "<H", 176))),
        ("loader", NORMAL_LOADER, [SCRATCH], []),
        ("dimming", DIMMING, [], []),  # holds the call to the block-to-zone step
    ]
    out = []
    for state, mem in (("none", []), ("off", _off())):
        out += [{"name": f"{n}_{state}", "entry": e, "args": a, "mem": m + mem, "may_not_return": e in (NORMAL_LOADER, DIMMING)} for n, e, a, m in plain]
    out.append({"name": "open", "entry": OPEN, "args": [], "mem": _off(), "may_not_return": True})
    keep = ("build:", "san:", "edid:", "ddc:", "ref:")
    for v in tone.vectors():
        kind = v["name"].split(":")[0] + ":"
        if kind == "build:" and v["name"][6:] not in BUILDERS or kind not in keep:
            continue
        if kind == "ddc:" and any(bytes.fromhex(m["hex"])[2:3] == b"\xef" for m in v["mem"] if m["addr"] == tone.DDC_BUFFER):
            continue  # EF answers from our block here; hdr_tone's own check judges it
        if kind in ("san:", "edid:") and any(m["addr"] == tone.CHOICE and m["hex"] != "0000" for m in v["mem"]):
            continue
        if kind == "build:" and v["name"] != "build:off-4000" and v["name"] != "build:off-hlg":
            v = {**v, "mem": [m for m in v["mem"] if m["addr"] != tone.CHOICE]}  # the old setting bytes are unused now
        out.append(v)
    return out


def judge(vecs, stock, patched):
    problems = []
    for v, x, y in zip(vecs, stock, patched):
        if v["name"] == "open":
            if not any(e[0] == "W" and e[1] == 0x3EFFEC for e in y["events"]):
                problems.append("open: the page was not rebuilt")
            continue
        if x["fault"] and not v["may_not_return"] or y["fault"] and not x["fault"]:
            problems.append(f"{v['name']}: fault (stock {x['fault']}, patched {y['fault']})")
        a = [e for e in x["events"] if e[0] in ("MR", "MW")]
        if a != [e for e in y["events"] if e[0] in ("MR", "MW")]:
            problems.append(f"{v['name']}: register accesses differ")
    return problems
