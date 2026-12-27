#!/usr/bin/env python3
"""Run the typed stock functions of stock/api.toml from compiled C in the emulator and check what they get, return, write and clobber.

    poetry run python -I compiler/patchkit/verify_api.py        # exit 0 pass, 1 a check failed

Two sets of runs, both from the main-loop state of the booted stock application:
  * calls: examples/stock_api/calls.c (our clang, the generated header): arguments that arrive at each stock function, results,
    effects on stock data, and values the compiler keeps in registers across the calls;
  * registers: a small assembly probe per function puts a marker in r2 and r10..r31 (and the unused argument registers), calls it,
    and lists the registers that changed. r10..r22 must be unchanged; r1 as well. A function that breaks r12 on purpose is the control.
The delay and flash-read hooks of the board profile are removed for the register probes where the stock code can run without them.
Offline; no device. Output in .mstarfw/patchkit/verify_api/.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import link  # noqa: E402
import patch  # noqa: E402

SOURCE = HERE / "examples/stock_api/calls.c"
# code and scratch in application heap the booted application has not reached (the patch cave is too small for all probes)
BASE, SCRATCH, REGS = 0x640000, 0x5F3000, 0x5F2000
LIST, ROW = 175, 176
MARK = 0x5A5A0000
KEPT = tuple(range(10, 23))  # what our compiler assumes a callee preserves (targets layer: callee_saved, besides r9)
UNHOOKED = ("delay_busy", "flash_read")
# calls made by the test functions: name -> argument count, then the argument tuples expected in order (None: not compared)
EXPECT = {
    "test_window": [("page_state_build", ()), ("window_show", (LIST, 1)), ("window_show", (0xFFFF, 1)), ("window_move", (ROW, 1234, 567)),
                    ("window_rect_get", (ROW, None)), ("window_move", (0x7D0, 1, 1)), ("window_focus_set", (ROW,)),
                    ("window_focus_get", ()), ("window_show", (LIST, 0)), ("window_focus_set", (ROW,))],
    "test_draw": [("text_record_load", (54, None)), ("text_colour_for_state", (187, 2, 0x11223344)),
                  ("osd_fill_surface_rect", (None, 0xFF00FF00, None)), ("osd_draw_primitive", (6, None, None, None))],
    "test_heap_time": [("heap_alloc", (64,)), ("heap_alloc", (4096,)), ("time_ms", ()), ("task_delay_ms", (25,)),
                       ("delay_busy_us", (7,)), ("dcache_flush", (None, 64))],
    "test_memory": [("memset", (None, 0x2A, 16)), ("memcpy", (None, None, 10)), ("strlen", (None,)), ("flash_read", (0x32080, None, 8)),
                    ("memset", (None, 0, 16)), ("flash_read_wrapper", (0x32080, 8, None))],
    "test_live": [("page_state_build", ()), ("window_show", (LIST, 1)), ("window_move", (ROW, 100, 200)), ("window_focus_set", (ROW,))],
}
BUFFER, RECT, RECORD, CONTEXT, MESSAGE, TEXT = (SCRATCH + n for n in (0x100, 0x110, 0x200, 0x300, 0x340, 0x380))
# register probes: name -> (arguments, needs the page globals)
PROBES = {
    "page_state_build": ((), True), "window_show": ((LIST, 1), True), "window_move": ((ROW, 100, 200), True),
    "window_focus_set": ((ROW,), True), "window_focus_get": ((), False), "window_rect_get": ((ROW, SCRATCH), True),
    "zui_invalidate_window": ((ROW,), True), "text_record_load": ((54, SCRATCH), False), "text_colour_for_state": ((187, 0, 0x1234), True),
    "osd_fill_surface_rect": ((BUFFER, 0xFF00FF00, RECT), False), "osd_draw_primitive": ((6, RECORD, CONTEXT, RECT), False),
    "zui_state_text_win_proc": ((187, MESSAGE), True), "osd_main_menu_action_dispatcher": ((0x999,), True),
    "heap_alloc": ((64,), False), "task_delay_ms": ((3,), False), "delay_busy_us": ((3,), False), "time_ms": ((), False),
    "memcpy": ((SCRATCH, TEXT, 32), False), "memset": ((SCRATCH, 1, 32), False), "strlen": ((TEXT,), False),
    "flash_read": ((0x32080, SCRATCH, 8), False), "flash_read_wrapper": ((0x32080, 8, SCRATCH), False),
    "dcache_flush": ((SCRATCH, 64), False),
}
CONTROL = "clobbers_r12"


def words(*values: int) -> str:
    return "".join(v.to_bytes(4, "little").hex() for v in values)


RECT_BYTES = b"".join(v.to_bytes(2, "little") for v in (321, 123, 45, 67)).hex()
PROBE_MEMORY = [
    {"addr": BUFFER, "hex": "00"}, {"addr": RECT, "hex": RECT_BYTES}, {"addr": RECORD, "hex": words(5, TEXT, 0xFFD9D9D9, 0x03016001)},
    {"addr": CONTEXT, "hex": words(0, RECT, 0, 0)}, {"addr": MESSAGE, "hex": words(0, 0x1E, CONTEXT)},
    {"addr": TEXT, "hex": "46005700" + "00" * 32},
]


def load_reg(reg: int, value: int) -> str:
    return f"\tbg.movhi r{reg},{value >> 16:#x}\n\tbg.ori r{reg},r{reg},{value & 0xFFFF:#x}\n"


def probe(name: str, args: tuple, page: bool) -> str:
    saved = range(9, 23)
    s = f"\t.section .text.probe_{name},\"ax\",@progbits\n\t.globl probe_{name}\nprobe_{name}:\n\tbn.addi r1,r1,-0x40\n"
    s += "".join(f"\tbn.sw {4 * (r - 9):#x}(r1),r{r}\n" for r in saved)
    if page:
        s += "\tbg.jal open_page_1\n"
    s += "".join(load_reg(r, MARK | r) for r in [2, *range(10, 32), *range(3 + len(args), 9)])
    s += "".join(load_reg(3 + i, v) for i, v in enumerate(args))
    s += f"\tbg.jal {name if name == CONTROL else 'stock_' + name}\n\tbg.sw -0x4(r1),r31\n" + load_reg(31, REGS)
    s += "".join(f"\tbg.sw {4 * r:#x}(r31),r{r}\n" for r in range(1, 31))
    s += "\tbg.lwz r30,-0x4(r1)\n\tbg.sw 0x7c(r31),r30\n"
    s += "".join(f"\tbn.lwz r{r},{4 * (r - 9):#x}(r1)\n" for r in saved)
    return s + "\tbn.addi r1,r1,0x40\n\tbt.jr r9\n"


def assembly() -> str:
    control = f"\t.section .text.{CONTROL},\"ax\",@progbits\n\t.globl {CONTROL}\n{CONTROL}:\n\tbn.addi r12,r12,1\n\tbt.jr r9\n"
    return control + "".join(probe(n, a, p) for n, (a, p) in {**PROBES, CONTROL: ((), False)}.items())


def bare_board(out: Path) -> Path:
    profile = patch.ROOT / f"emulator-rs/data/boards/{patch.BOARD}.json"
    data = json.loads(profile.read_text())
    for hook in UNHOOKED:
        del data["hooks"][hook]
    board = out / "board_without_hooks.json"
    # register tables are named relative to the profile's folder
    data["registers"]["table"] = str(profile.parent / data["registers"]["table"].removeprefix("emulator-rs/data/boards/"))
    board.write_text(json.dumps(data))
    return board


def run(built: dict, out: Path, tag: str, names: list, mem: list, callees: dict) -> dict:
    code, syms = built["bin"], built["symbols"]
    vectors = [{"name": n, "entry": syms[n], "ranges": [[BASE, BASE + len(code)]], "args": [3] if n == "test_live" else [], "mem": mem,
                "pokes": [{"addr": BASE, "old": "", "hex": code.hex()}], "callees": callees} for n in names]
    path = out / f"vectors_{tag}.json"
    path.write_text(json.dumps(vectors))
    text = patch.run([patch.tool("function_trace"), "run", patch.DUMP, path])
    return {row["name"]: row for row in map(json.loads, text.splitlines())}


def stores(row: dict, base: int, count: int) -> dict[int, int]:
    """Last word stored at each index of the array at `base`."""
    return {(e[1] - base) // 4: e[3] for e in row["events"] if e[0] == "W" and base <= e[1] < base + 4 * count}


def check_calls(rows: dict, syms: dict, app: bytes, problems: list) -> None:
    def expect(test: str, what: str, got, want) -> None:
        if got != want:
            problems.append(f"{test}: {what}: got {got!r}, want {want!r}")

    names = {syms[f"stock_{n}"]: n for calls in EXPECT.values() for n, _ in calls}
    for test, calls in EXPECT.items():
        row = rows[test]
        expect(test, "fault", row["fault"], None)
        expect(test, "preserved registers", row["abi"], [])
        seen = [(names.get(e[1], hex(e[1])), e[2] if len(e) > 2 else []) for e in row["events"] if e[0] in ("C", "C?")]
        seen = [c for c in seen if c[0] in {n for n, _ in calls}]
        expect(test, "calls", [n for n, _ in seen], [n for n, _ in calls])
        for (name, want), (_, got) in zip(calls, seen):
            expect(test, f"arguments of {name}", [g if w is not None else None for g, w in zip(got, want)], list(want))

    o = stores(rows["test_window"], 0x5F0000, 32)
    u32 = lambda a: int.from_bytes(app[a - patch.APP_BASE:a - patch.APP_BASE + 4], "little")  # noqa: E731
    page, positions = syms["stock_osd_tables"] + 0x30, u32(syms["stock_page_position_tables"] + 4)
    expect("test_window", "page globals", [o.get(i) for i in (20, 0, 1, 2, 3)], [1, 1, u32(page + 4), u32(page) & 0xFFFF, positions])
    expect("test_window", "show, shown bit, show(0xffff)", [o.get(i) for i in (4, 5, 6)], [1, 1, 0])
    at = 1234 | 567 << 16
    expect("test_window", "move, rect_get, rect array, bad id", [o.get(i) for i in (7, 8, 9, 10)], [1, at, at, 0])
    expect("test_window", "focus set, get, word", [o.get(i) for i in (11, 12, 13)], [1, ROW, ROW])
    expect("test_window", "hide, shown bit, focus on a hidden window", [o.get(i) for i in (14, 15, 16)], [1, 0, 0])

    o = stores(rows["test_draw"], 0x5F0000, 8)
    entry = app[0x3F061C + 54 * 12 - patch.APP_BASE:][:12]
    expect("test_draw", "text record", [o.get(0), o.get(1), o.get(2)],
           [entry[0] | 3 << 8, int.from_bytes(entry[4:8], "little"), int.from_bytes(entry[8:11], "little")])
    expect("test_draw", "colour outside pages 1 and 2", o.get(3), 0x11223344)
    expect("test_draw", "returned after drawing", o.get(4), 1)
    writes = [(e[1], e[2], e[3]) for e in rows["test_draw"]["events"] if e[0] == "W"]
    for what, store in (("fill x", (0x52E7D8, 2, 321)), ("fill y", (0x52E7DA, 2, 123)), ("fill w", (0x52E7DC, 2, 45)),
                        ("fill h", (0x52E7DE, 2, 67)), ("fill colour", (0x52E7EC, 4, 0xFF00FF00))):
        expect("test_draw", what, store in writes, True)

    o = stores(rows["test_heap_time"], 0x5F0000, 8)
    a, b = o.get(0, 0), o.get(1, 0)
    expect("test_heap_time", "two blocks above the image, apart", a > patch.APP_BASE + len(app) and b >= a + 64, True)
    expect("test_heap_time", "blocks keep what was written", o.get(2), 0xFFFFFFFF)
    expect("test_heap_time", "tick advance by the delay", (o.get(3, 0) >= 25, o.get(4, 0) >= 25), (True, True))

    o = stores(rows["test_memory"], 0x5F0000, 8)
    flash = int.from_bytes(patch.read_dump()[0x32080:0x32084], "little")
    expect("test_memory", "strlen, fill byte, flash reads", [o.get(i) for i in range(6)], [9, 0x2A, 1, flash, 1, flash])

    o = stores(rows["test_live"], 0x5F0000, 14)
    expect("test_live", "values kept across stock calls", [o.get(i) for i in range(14)], [MARK_LIVE + i + 3 * (i + 1) for i in range(14)])


MARK_LIVE = 0x5A5A5A5A


def changed_registers(row: dict, args: tuple) -> list[int]:
    after = stores(row, REGS, 32)
    marked = [2, *range(10, 32), *range(3 + len(args), 9)]
    return sorted(r for r in marked if after.get(r) != MARK | r)


def main() -> int:
    out = patch.WORK / "verify_api"
    out.mkdir(parents=True, exist_ok=True)
    (out / "probes.s").write_text(assembly())
    built = link.link([SOURCE, out / "probes.s"], BASE, out)
    syms, app = built["symbols"], patch.stock_image().read_bytes()
    problems: list[str] = []
    callees = {str(syms[f"stock_{n}"]): {"nargs": len(a)} for calls in EXPECT.values() for n, a in calls}
    live = [{"addr": 0x5F1000, "hex": words(*(MARK_LIVE + i for i in range(14)))}]
    check_calls(run(built, out, "calls", list(EXPECT), live, callees), syms, app, problems)

    probes = {**PROBES, CONTROL: ((), False)}
    names = [f"probe_{n}" for n in probes]
    real = patch.run
    board = bare_board(out)
    patch.run = lambda cmd, timeout=3600: real([*cmd, "--board", board], timeout)
    try:
        rows = run(built, out, "registers", names, PROBE_MEMORY, {})
    finally:
        patch.run = real
    registers = {}
    for name, (args, _) in probes.items():
        row = rows[f"probe_{name}"]
        changed = changed_registers(row, args)
        registers[name] = {"fault": row["fault"], "changed": [f"r{r}" for r in changed], "instructions": row["steps"]}
        broken = [f"r{r}" for r in changed if r in KEPT]
        if name == CONTROL:
            if broken != ["r12"]:
                problems.append(f"control: the probe did not report the changed r12 ({broken})")
        elif row["fault"] or broken or row["abi"]:
            problems.append(f"probe {name}: fault {row['fault']}, preserved registers changed {broken}, {row['abi']}")
    report = {"image_sha256": built["image_sha256"], "result": "FAIL" if problems else "pass", "problems": problems,
              "calls": {t: len(c) for t, c in EXPECT.items()}, "registers": registers}
    (out / "report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
