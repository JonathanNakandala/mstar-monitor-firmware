"""Test inputs for the five hooks, and how to judge them.

While page 1 does not use the relocated tables, or the focus or window is another one, the
hooks behave as stock. With them in use and our row focused, the select key flips the RAM value. The opener points the
page at tables of two more windows. The visible behaviour is checked by the key walk."""
import struct

OPEN, SHOW, MOVE, PROC, ACTION = 0x290F46, 0x298A93, 0x298612, 0x299875, 0x28DF9B
WINDOW_VAR, FOCUS = 0x46A4CC, 0x3FE22C
NEW_WINDOWS, PAGE1_TABLE, STOCK_WINDOWS = 0x560000, 0x3EFFEC, 0x3E7C14  # NEW_WINDOWS: where the vectors put the block
WORD = NEW_WINDOWS + 1223 * 44 + 8
MESSAGE = 0x534700
STOCK_LIKE = []  # per vector: must behave exactly as stock
BITMAPS = 0x534500  # our own words for the visible and disabled bitmaps


def _mem(*words):
    return [{"addr": at, "hex": struct.pack(fmt, value).hex()} for at, fmt, value in words]


def _state(active, focus):
    return _mem((PAGE1_TABLE + 4, "<I", NEW_WINDOWS if active else STOCK_WINDOWS), (WINDOW_VAR, "<I", NEW_WINDOWS if active else STOCK_WINDOWS), (FOCUS, "<H", focus), (WORD, "<I", 0))


def _page():
    """What opening page 1 sets for ShowWindow and MoveWindow with the stock tables: page, count, table pointers, and
    all-zero bitmaps (every window hidden)."""
    words = ((0x46E134, 1), (0x46A4E0, 1221), (0x46A4EC, 0x3F67C0), (0x46A4DC, 0x3F18D8), (0x46E1C0, BITMAPS),
             (0x46E1C4, BITMAPS + 0x100))
    return _mem(*((at, "<I", value) for at, value in words)) + [{"addr": BITMAPS, "hex": "00" * 0x200}]


def vectors():
    # The block is preset: malloc on a machine that never booted is meaningless. The first open is checked by the walk.
    plan = [("open", OPEN, [], _mem((PAGE1_TABLE + 4, "<I", NEW_WINDOWS)), False),
            ("show_stock_tables", SHOW, [175, 0], _page() + _state(False, 176), True),
            ("move_stock_tables", MOVE, [187, 100, 100], _page() + _state(False, 176), True),
            ("paint_other_window", PROC, [187, MESSAGE], _state(True, 176) + _mem((MESSAGE + 4, "<I", 0x2A)), True),
            ("paint_other_message", PROC, [1222, MESSAGE], _state(True, 176) + _mem((MESSAGE + 4, "<I", 0x2A)), True),
            ("select_other_row", ACTION, [0x2B2], _state(True, 176), True),
            ("select_stock_tables", ACTION, [0x2B2], _state(False, 1221), True),
            ("select_our_row", ACTION, [0x2B2], _state(True, 1221), False),
            ("other_key_our_row", ACTION, [0x2AC], _state(True, 1221), True)]
    STOCK_LIKE[:] = [p[4] for p in plan]
    # The opener builds the whole page and may pass the tracer's step limit; only its table writes are judged.
    return [{"name": n, "entry": e, "args": a, "mem": m, "may_not_return": e == OPEN} for n, e, a, m, _ in plan]


def judge(vecs, stock, patched):
    problems = []
    for v, same, x, y in zip(vecs, STOCK_LIKE, stock, patched):
        # The opener draws the whole page and runs past the step limit in both; only its table writes are judged.
        if v["name"] != "open" and (x["fault"] or y["fault"]):
            problems.append(f"{v['name']}: fault (stock {x['fault']}, patched {y['fault']})")
        if same:
            for kind in ("MR", "MW"):
                if [e for e in x["events"] if e[0] == kind] != [e for e in y["events"] if e[0] == kind]:
                    problems.append(f"{v['name']}: register accesses differ")
            if x["r3"] != y["r3"]:
                problems.append(f"{v['name']}: result {x['r3']} against {y['r3']}")
        stored = {e[1] for e in y["events"] if e[0] == "W"}
        if v["name"] == "select_our_row" and not (WORD in stored and y["r3"] == 1):
            problems.append(f"{v['name']}: the value was not flipped (result {y['r3']})")
        if v["name"] != "select_our_row" and v["entry"] != OPEN and WORD in stored:
            problems.append(f"{v['name']}: the value was written")
        if v["name"] == "open" and PAGE1_TABLE not in stored:
            problems.append(f"{v['name']}: the page table was not repointed")
    return problems
