#!/usr/bin/env python3
"""Draw the memory map of the Dell UP2718Q for docs/chip/memory.md. Needs no firmware and opens no device.

  poetry run python scripts/gen_memory_map.py           draw docs/chip/images/memory-map.svg
  poetry run python scripts/gen_memory_map.py --check   write nothing; exit 1 if the picture is out of date

Areas of the DRAM come from the table on the page itself, banks from the table in docs/chip/registers.md. Both are compared with
the emulator's data for the Dell where that has the same address, so that page and tools cannot drift apart. A row of the page
that this script has no short name for stops it.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGE = REPO / "docs/chip/memory.md"
REGISTERS = REPO / "docs/chip/registers.md"
BOARD = REPO / "emulator-rs/data/boards/dell-up2718q.json"
POLICY = REPO / "emulator-rs/crates/binlint/data/policy.json"
WINDOWS = REPO / "emulator-rs/crates/emu-bus/src/map.rs"
STATISTICS = REPO / "emulator-rs/crates/vpanel/src/firmware.rs"
PICTURE = REPO / "docs/chip/images/memory-map.svg"
MIB = 1 << 20

PROGRAM, DATA, STACK, PICTURES, OTHER = "#9dc3f5", "#f9cf66", "#f28b8c", "#8fd9c8", "#d9d9d9"
UNKNOWN, PROTECTED = "url(#unknown)", "url(#protected)"
# The rows of the page's DRAM table: how each begins, then the name and the fill in the picture.
ROWS = (("Start-up code and interrupt", "Start-up code, interrupts", PROGRAM), ("The application", "The program", PROGRAM),
        ("Its variables", "The program's variables", DATA), ("The heap", "Heap", OTHER), ("No owner found", "No owner found", UNKNOWN),
        ("Belongs to the secure processor", "Protected", PROTECTED), ("Buffers for drawing the menu", "Menu picture buffers", PICTURES),
        ("The pool for", "Frame buffers", PICTURES))
BANKS = {"SPI flash controller": "flash controller", "Video scaler and picture processing": "scaler",
         "Graphics layers: where the menu picture is and how it is shown": "menu layers", "HDMI receivers": "HDMI"}


def svg_module():
    spec = importlib.util.spec_from_file_location("memory_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def need(ok: bool, words: str) -> None:
    if not ok:
        raise SystemExit(f"error: {words}")


def table(path: Path, heading: str) -> list[list[str]]:
    """The cells of the first table under a heading, without its two head lines."""
    text = path.read_text(encoding="utf-8")
    need(text.count(f"\n{heading}\n") == 1, f"{path.name}: no heading {heading!r}")
    lines = text.split(f"\n{heading}\n")[1].split("\n")
    first = next(i for i, line in enumerate(lines) if line.startswith("|"))
    rows = []
    for line in lines[first:]:
        if not line.startswith("|"):
            break
        rows.append([re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", c).strip() for c in line.strip("|").split("|")])
    return rows[2:]


def number(cell: str) -> int:
    found = re.search(r"0x([0-9A-Fa-f]+)", cell)
    need(found is not None, f"no address in {cell!r}")
    return int(found[1], 16)


def dram() -> dict[str, dict]:
    """The page's areas by name in the picture, checked against the emulator's data for this monitor."""
    out: dict[str, dict] = {}
    for start, end, use, origin in table(PAGE, "## DRAM while the monitor runs"):
        known = [(name, fill) for words, name, fill in ROWS if use.startswith(words)]
        need(len(known) == 1, f"{PAGE.name}: the picture has no place for {use!r}")
        name, fill = known[0]
        low = number(start)
        size = re.search(r"(\d+) MiB further", end)
        high = low + int(size[1]) * MIB if size else number(end) if end else None
        out[name] = {"start": low, "end": high, "fill": fill, "origin": origin.split(";")[0].lower(), "about": ["about " if "about" in c else "" for c in (start, end)]}
    need(len(out) == len(ROWS), f"{PAGE.name}: a row the picture needs is gone")
    board = json.loads(BOARD.read_text(encoding="utf-8"))
    heap = json.loads(POLICY.read_text(encoding="utf-8"))["ram"]["heap"]
    need((out["Heap"]["start"], out["Heap"]["end"]) == (int(heap["base"], 16), int(heap["end"], 16)), "page and tools disagree about the heap")
    need(int(board["boot"]["prefix"], 16) & ~0xFFF == out["Start-up code, interrupts"]["start"], "page and emulator disagree about the start-up code")
    need(out["The program"]["start"] < int(board["boot"]["app_entry"], 16) < out["The program"]["end"], "the program does not start inside itself")
    low = sorted((a for a in out.values() if a["end"]), key=lambda a: a["start"])
    need(all(a["end"] <= b["start"] for a, b in zip(low, low[1:])), f"{PAGE.name}: areas overlap")
    return out


def facts() -> dict:
    board = json.loads(BOARD.read_text(encoding="utf-8"))
    stacks = {r["name"]: (int(r["low"], 16), int(r["high"], 16)) for r in board["stack"]["regions"]}
    windows = WINDOWS.read_text(encoding="utf-8")
    page_windows = {number(r[0]) for r in table(PAGE, "## The big picture")}
    base = {n: int(re.search(rf"const {n}: Addr = Addr::new\((0x[0-9a-fA-F_]+)\)", windows)[1].replace("_", ""), 16)
            for n in ("UNCACHED", "MMIO", "SRAM", "WINDOW")}
    need(page_windows == {0, *base.values()}, f"{PAGE.name}: the big picture and the emulator name different windows")
    statistics = re.search(r"const DRAM_STATS: u32 = 0x8000_0000 \+ (0x[0-9A-F_]+);", STATISTICS.read_text(encoding="utf-8"))
    page = PAGE.read_text(encoding="utf-8")
    protected = re.search(r"`(0x\w+)` to `(0x\w+)`, is set up as write-protected", page)
    blank = re.search(r"Above `(0x\w+)` the Dell's chip is blank", page)
    need(bool(statistics and protected and blank), "a sentence or constant the picture is drawn from is gone")
    return {"base": base, "stacks": stacks, "stage2": int(board["boot"]["stage2"], 16), "flash": board["flash"]["size"],
            "statistics": int(statistics[1].replace("_", ""), 16), "locked": (int(protected[1], 16), int(protected[2], 16)),
            "blank": int(blank[1], 16)}


def banks() -> list[tuple[int, int, str]]:
    out = []
    for cell, block, _ in table(REGISTERS, "## Which banks belong to which block"):
        for part in cell.split(","):
            ends = [int(n, 16) for n in re.findall(r"0x([0-9A-Fa-f]+)", part)]
            out.append((ends[0], ends[-1], block))
    need(set(BANKS) <= {b for _, _, b in out}, f"{REGISTERS.name}: a block the picture names is gone")
    return out


class Column:
    """A tall bar for the addresses from `low` to `high`, with names beside it, joined by lines where they had to move."""

    def __init__(self, s, x: int, top: int, height: int, low: int, high: int):
        self.s, self.x, self.top, self.height, self.low, self.high = s, x, top, height, low, high
        self.labels: list[tuple[float, list[str]]] = []
        self.w = 44
        s.rect(x, top, self.w, height, UNKNOWN)

    def y(self, address: int) -> float:
        return self.top + (address - self.low) / (self.high - self.low) * self.height

    def area(self, start: int, end: int, fill: str, words: list[str], least: float = 3) -> None:
        a = self.y(start)
        h = max(self.y(end) - a, least)
        self.s.rect(self.x, a, self.w, h, fill, "#5c5c5c" if h > 6 else "")
        if words:
            self.labels.append((a + min(h / 2, 40), words))

    def tick(self, address: int, words: list[str]) -> None:
        y = self.y(address)
        self.s.line(self.x - 5, y, self.x + self.w + 5, y, "#191919", 2)
        self.labels.append((y, words))

    def finish(self, S) -> None:
        self.s.rect(self.x, self.top, self.w, self.height, "none", "#5c5c5c")
        placed, last = [], self.top - 8.0
        for y, words in sorted(self.labels, key=lambda label: label[0]):
            placed.append([max(y - 8, last + 9), y, words])
            last = placed[-1][0] + 16 * len(words)
        room = self.top + self.height + 9.0  # and back from the bottom, so that the last names stay beside the bar
        for one in reversed(placed):
            room = one[0] = min(one[0], room - 9 - 16 * len(one[2]))
        need(room >= self.top - 8, "the names beside a bar do not fit")
        for at, y, words in placed:
            self.s.path([(self.x + self.w, y), (self.x + self.w + 8, y), (self.x + self.w + 16, at + 8), (self.x + self.w + 20, at + 8)], "#8a8a8a", 1)
            for i, line in enumerate(words):
                self.s.text(self.x + self.w + 24, at + 12 + 16 * i, line, size=13, fill=S.INK if i == 0 else S.SOFT, weight="600" if i == 0 else "normal")


def h(address: int) -> str:
    return f"0x{address:08X}"


def lines(name: str, a: dict, *more: str) -> list[str]:
    """Name, start, end and origin of an area. The page's "about" and a missing end are said."""
    if a["end"] is None:
        return [name, f"from {h(a['start'])}", *more, f"end not known ({a['origin']})"]
    return [name, f"{a['about'][0]}{h(a['start'])}", f"to {a['about'][1]}{h(a['end'])}", *more, f"({a['origin']})"]


def picture() -> str:
    S = svg_module()
    areas, f, blocks = dram(), facts(), banks()
    b = f["base"]
    s = S.Svg(760, 1110, "Memory map of the Dell UP2718Q while its stock firmware M2T102 runs")
    s.parts.append('<defs><pattern id="unknown" width="8" height="8" patternUnits="userSpaceOnUse"><rect width="8" height="8" fill="#fafafa"/>'
                   '<circle cx="4" cy="4" r="0.9" fill="#a8a8a8"/></pattern><pattern id="protected" width="6" height="6" patternUnits="userSpaceOnUse" '
                   'patternTransform="rotate(45)"><rect width="6" height="6" fill="#8a8a8a"/><rect width="2.5" height="6" fill="#e2e2e2"/></pattern></defs>')
    s.text(16, 28, "What is where in memory", size=18, weight="600")
    s.text(16, 48, "Dell UP2718Q, stock firmware M2T102, main processor. Each bar is to scale; the lowest address is at the top.", size=13, fill=S.SOFT)
    legend = ((PROGRAM, "program"), (DATA, "variables"), (STACK, "stack"), (OTHER, "heap"), (PICTURES, "pictures"), (PROTECTED, "protected"),
              (UNKNOWN, "nothing known"))
    x = 16
    for fill, words in legend:  # one row; the widths are counted, not measured
        s.rect(x, 62, 16, 14, fill, "#767676")
        s.text(x + 21, 74, words, size=13)
        x += 33 + round(len(words) * 6.4)
    s.line(x, 69, x + 18, 69, S.INK, 2)
    s.text(x + 23, 74, "start known, end not", size=13)

    top, height, end = 130, 620, areas["Frame buffers"]["end"]
    program, last = areas["Start-up code, interrupts"]["start"], areas["Protected"]["start"]
    for x, title, under in ((16, "All addresses", "4 GiB"), (258, "1: main memory", f"0 to {end // MIB} MiB"),
                            (506, "2: the program's part", f"{program // MIB} to {last // MIB} MiB")):
        s.text(x, 104, title, size=14, weight="600")
        s.text(x, 121, under, size=13, fill=S.SOFT)

    whole = Column(s, 16, top, height, 0, 1 << 32)
    whole.area(0, end, PICTURES, ["1: main memory (DRAM)", "0x00000000", f"used up to {h(end)}", "(code, calculated)", "At power-on the flash", "is here first (code)"])
    whole.area(b["UNCACHED"], b["MMIO"], "#ffffff", ["Main memory again,", "past the cache", f"{h(b['UNCACHED'])}", "how far: not known", "(inferred)"])
    whole.area(b["MMIO"], b["MMIO"] + 1, "#191919", ["Registers", f"{h(b['MMIO'])} (code)"], 4)
    whole.area(b["SRAM"], b["SRAM"] + 1, "#191919", ["Memory in the chip", f"{h(b['SRAM'])} (code)"], 4)
    whole.area(b["WINDOW"], b["WINDOW"] + f["flash"], "#191919", ["Flash chip", f"{h(b['WINDOW'])} (code)"], 4)
    whole.finish(S)

    main = Column(s, 258, top, height, 0, end)
    main.area(program, areas["Heap"]["end"], PROGRAM, ["2: the program's part", f"{h(program)}", f"to {h(areas['Heap']['end'])}"])
    main.area(last, last + 1, PROTECTED, lines("Protected", areas["Protected"]))
    main.tick(f["stage2"], ["Boot stage 2", f"{h(f['stage2'])}, at start-up", "(code)"])
    main.area(areas["Menu picture buffers"]["start"], areas["Menu picture buffers"]["end"], PICTURES, lines("Menu picture buffers", areas["Menu picture buffers"]))
    main.area(areas["Frame buffers"]["start"], end, PICTURES, lines("Frame buffers", areas["Frame buffers"], f"{(end - areas['Frame buffers']['start']) // MIB} MiB for the video"))
    main.tick(f["statistics"], ["Backlight statistics", f"from {h(f['statistics'])}", "inside the pool's range", "(emulator)"])
    main.finish(S)

    near = Column(s, 506, top, height, program, last + MIB // 2)
    stack = f["stacks"]["main"]
    need(areas["Heap"]["start"] <= stack[0] < stack[1] < areas["Heap"]["end"], "the main stack is not in the heap")
    near.area(program, areas["Start-up code, interrupts"]["end"], "#2f6fbd", lines("Start-up code, interrupts", areas["Start-up code, interrupts"]))
    near.area(areas["The program"]["start"], areas["The program"]["end"], PROGRAM,
              [*lines("The program", areas["The program"]), "Line at the left: set as", "write-protected (inferred)"])
    s.line(500, near.y(f["locked"][0]), 500, near.y(f["locked"][1]), S.INK, 2.5)
    near.area(areas["The program's variables"]["start"], areas["The program's variables"]["end"], DATA, lines("The program's variables", areas["The program's variables"]))
    heap = areas["Heap"]
    near.area(heap["start"], heap["end"], OTHER, [])
    near.area(*stack, STACK, [f"Main stack, {(stack[1] - stack[0]) >> 10} KB", f"from {h(stack[1])} down", "taken from the heap (code)"])
    near.labels.append((near.y(heap["start"] + (heap["end"] - heap["start"]) // 2), lines("Heap", heap)))
    near.area(areas["No owner found"]["start"], areas["No owner found"]["end"], UNKNOWN, lines("No owner found", areas["No owner found"])[:-1])
    near.area(last, last + MIB // 2, PROTECTED, ["Protected", f"from {h(last)}", "end not known (code)"])
    near.finish(S)

    y = 800
    s.text(16, y, "The three thin lines of the first bar, enlarged", size=14, weight="600")
    s.text(16, y + 18, "Each at its own scale; the lowest address is at the left.", size=13, fill=S.SOFT)

    def wide(y, title, low, high):
        s.text(16, y, title, size=13, weight="600")
        s.rect(16, y + 8, 728, 24, UNKNOWN, "#5c5c5c")
        return lambda a: 16 + (a - low) / (high - low) * 728

    def under(at, y, words, anchor="middle"):
        s.line(at, y + 8, at, y + 38, S.INK, 1.5)
        at = 744 if at > 700 else at
        for i, line in enumerate(words):
            s.text(at, y + 52 + 15 * i, line, size=13, fill=S.INK if i == 0 else S.SOFT, anchor=anchor)

    y += 46
    per_bank = 0x200
    shown = 0x1800
    need(max(e for _, e, _ in blocks) < shown, f"{REGISTERS.name}: a bank beyond the picture")
    at = wide(y, f"Registers: bank n begins at {h(b['MMIO'])} + 0x{per_bank:X} × n. Drawn: banks 0 to 0x{shown - 1:X} (code)", 0, shown)
    for low, high, _ in blocks:
        s.rect(at(low), y + 8, max(at(high + 1) - at(low), 1.5), 24, "#5c5c5c")
    for block, words in BANKS.items():
        low = min(lo for lo, _, name in blocks if name == block)
        high = max(hi for _, hi, name in blocks if name == block)
        anchor = "start" if low < 0x200 else "end" if block.startswith("Video") else "start" if block.startswith("Graphics") else "end" if low > shown * 0.9 else "middle"
        under(at((low + high) / 2 if anchor == "middle" else low), y, [words, f"{h(b['MMIO'] + per_bank * low)}"], anchor)

    y += 92
    stage1, prefix = f["stacks"]["stage1"][1], f["stacks"]["prefix"][1]
    size = 0x3000
    at = wide(y, "Memory in the chip: used before the main memory works (code). Its size is not known", 0, size)
    for high in (prefix, stage1):  # where the stacks end at the low side is not known
        x = at(high - b["SRAM"])
        s.arrow(x, y + 20, x - 60, y + 20, "#b3383a")
    under(at(prefix - b["SRAM"]), y, ["stack of the start-up code", f"from {h(prefix)} down"])
    under(at(stage1 - b["SRAM"]), y, ["stack of boot stage 1", f"from {h(stage1)} down"])

    y += 92
    at = wide(y, f"Flash chip: {f['flash'] // MIB} MiB, read as if it were memory (code)", 0, f["flash"])
    s.rect(16, y + 8, at(f["blank"]) - 16, 24, PROGRAM, "#5c5c5c")
    s.rect(at(f["blank"]), y + 8, 744 - at(f["blank"]), 24, "#ffffff", "#5c5c5c")
    under(at(f["blank"]), y, [f"{h(b['WINDOW'] + f['blank'])}: blank from here (seen)"], "start")
    s.text(16, y + 52, "Dell's firmware", size=13)
    return s.document()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if the picture is out of date")
    args = ap.parse_args(argv)
    drawn = picture()
    if args.check:
        same = PICTURE.is_file() and PICTURE.read_text(encoding="utf-8") == drawn
        if not same:
            print(f"out of date: {PICTURE.relative_to(REPO)}; run {Path(__file__).name}")
        return 0 if same else 1
    PICTURE.parent.mkdir(parents=True, exist_ok=True)
    PICTURE.write_text(drawn, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
