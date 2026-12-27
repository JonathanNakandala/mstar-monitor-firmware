#!/usr/bin/env python3
"""Write docs/chip/register-reference.md and the pages beside it. Needs no firmware and opens no device.

  poetry run python scripts/gen_register_reference.py           write the pages
  poetry run python scripts/gen_register_reference.py --check   write nothing; exit 1 if a page is out of date

The meanings are in scripts/register_meanings.tsv; the header of that file explains the columns. Which monitors'
firmware uses a bank comes from emulator-rs/data/banks/bank_names.tsv, the protected ranges from
emulator-rs/data/boards/refused_spans.json.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import docblocks

REPO = Path(__file__).resolve().parents[1]
COMMAND = "poetry run python scripts/gen_register_reference.py"
DATA = "scripts/register_meanings.tsv"
BANKS = "emulator-rs/data/banks/bank_names.tsv"
REFUSED = "emulator-rs/data/boards/refused_spans.json"
INDEX = "docs/chip/register-reference.md"
FOLDER = "docs/chip/register-reference"

# Banks that are not described at all, on top of the refused spans: copy protection, the secure processor, keys and
# the chip's one-time memory, or banks that may belong to them. Unknown means protected.
CLOSED_BANKS = (0x1033, 0x103A, 0x1702, 0x170D, 0x1712, 0x1715, 0x1718, 0x171A, 0x171B, 0x171D, 0x1730, 0x1738,
                0x173A, 0x173F)

EVIDENCE = {"seen": "Seen", "code": "Code", "emulator": "Emulator", "inferred": "Inferred",
            "driver": "Inferred (driver code)", "unknown": "Not understood"}
ACCESS = ("R", "W", "RW", "?", "-")
RISKS = {"hardware": "**hardware**", "data": "**data**", "hang": "**hang**", "picture": "picture", "none": "none known",
         "unknown": "?"}
FAMILIES = {"dell": "Dell UP2718Q", "ktc": "KTC M27P20P", "gp27u": "Cooler Master GP27U", "samsung": "Samsung G5",
            "lg28mq780": "LG 28MQ780", "hp": "HP U28"}

PAGES = {
    "pins": ("Pins, fans, buttons and lights", "Pins", (
        (0x0004, 0x0004, "Pins"),
        (0x0005, 0x0005, "PWM channels 0 to 9"),
        (0x003A, 0x003A, "Voltage inputs (ADC)"),
        (0x103C, 0x103D, "PWM channels 10 to 15"),
    )),
    "system": ("Start-up, flash, timers, clocks and memory", "System", (
        (0x0003, 0x0003, "Hand-over from the standby processor"),
        (0x0008, 0x0008, "Flash read controller"),
        (0x0009, 0x000E, "Flash command engines"),
        (0x0010, 0x0010, "Small start-up registers"),
        (0x002B, 0x002C, "Timers, watchdog and power-down"),
        (0x1009, 0x1009, "Copy engine"),
        (0x100F, 0x100F, "Early start-up"),
        (0x1018, 0x1019, "Hardware lock and interrupt controller"),
        (0x101E, 0x101F, "Chip identification, clock switches and routing"),
        (0x1220, 0x122F, "Memory controllers and clock generators"),
    )),
    "inputs": ("Inputs: DisplayPort, HDMI, control messages and capture", "Inputs", (
        (0x0011, 0x001C, "DisplayPort and HDMI ports"),
        (0x0028, 0x0028, "DisplayPort receiver settings"),
        (0x002F, 0x0031, "HDMI port switches"),
        (0x0035, 0x0035, "HDMI port switches"),
        (0x003E, 0x003F, "Control messages and EDID memory"),
        (0x1021, 0x1025, "Video input front end"),
        (0x1302, 0x1312, "Input capture and measurement"),
        (0x1603, 0x1630, "DisplayPort receivers"),
        (0x1704, 0x173F, "HDMI receivers"),
    )),
    "scaler": ("Video scaler and picture processing", "Scaler", (
        (0x102B, 0x102B, "Second window"),
        (0x102F, 0x102F, "Video scaler"),
        (0x1318, 0x131A, "Direct windows into the scaler"),
        (0x137A, 0x137A, "Direct window into the HDR block"),
    )),
    "backlight": ("Backlight: local dimming and the LED link", "Backlight", (
        (0x0033, 0x0033, "Backlight side registers"),
        (0x1010, 0x1010, "Backlight frame engine"),
        (0x1011, 0x1011, "LED serial link"),
    )),
    "drawing": ("Menu drawing and graphics layers", "Drawing", (
        (0x1028, 0x1028, "2D drawing engine"),
        (0x1029, 0x1029, "Overlay (menu) engine"),
        (0x1202, 0x120F, "Graphics layers"),
    )),
    "output": ("Panel output and sound", "Output and sound", (
        (0x1106, 0x1117, "Panel clock and output stage"),
        (0x111A, 0x1122, "Panel link and its side channel"),
        (0x112A, 0x112D, "Sound"),
        (0x112E, 0x1140, "Panel link: main stream and training"),
        (0x1403, 0x1403, "Sound mute"),
    )),
}
# The dimming registers are a page of the video scaler, shown with the backlight.
DIMMING = 0x2E

WARNING = """> [!WARNING]
> **Knowing a register does not make it safe to write.** Some writes can damage hardware (the panel's power and clock,
> the LEDs, the fan), erase the flash chip or stop the monitor until mains power is removed. Never write a register on a
> real monitor because it is listed here. Reading a wrong address can also
> [hang the monitor]({registers}#registers-that-are-dangerous-to-read)."""


class DataError(SystemExit):
    def __init__(self, text: str):
        super().__init__(f"error: {DATA}: {text}")


@dataclass(frozen=True)
class Span:
    bank: int
    sub: int | None
    first: int
    last: int

    def keys(self) -> list[tuple[int, int]]:
        """(sub-bank or -1, register number) of every byte register of the span."""
        if self.sub is None:
            return [(-1, n) for n in range(self.first, self.last + 1)]
        return [(self.sub, self.bank << 8 | n) for n in range(self.first, self.last + 1)]


@dataclass(frozen=True)
class Row:
    where: str
    spans: tuple[Span, ...]
    bits: str
    access: str
    evidence: str
    risk: tuple[str, ...]
    text: str

    @property
    def copy(self) -> bool:
        """A copy for a port or unit this monitor does not use: listed apart and not counted."""
        return self.text.startswith("Unused copy:")

    @property
    def area(self) -> bool:
        return self.where.endswith(":00-ff")


def address(register: int) -> int:
    """The main processor's address of a register number."""
    return 0xA0000000 + 2 * register - (register & 1)


def span(text: str) -> Span:
    if m := re.fullmatch(r"(102[bf])/([0-9a-f]{2}):([0-9a-f]{2})(?:-([0-9a-f]{2}))?", text):
        bank, sub, first = (int(m[i], 16) for i in (1, 2, 3))
        return Span(bank, sub, first, int(m[4], 16) if m[4] else first)
    if m := re.fullmatch(r"0x([1-9a-f][0-9a-f]{2,5})(?:-0x([1-9a-f][0-9a-f]{2,5}))?", text):
        first = int(m[1], 16)
        last = int(m[2], 16) if m[2] else first
        return Span(first >> 8, None, first, last)
    raise DataError(f"not a register or a run: {text}")


def refused(root: Path) -> list[tuple[int, int]]:
    """(first, last) register numbers that are never described."""
    data = json.loads((root / REFUSED).read_text(encoding="utf-8"))
    spans = [(int(s["start"], 16), int(s["end"], 16) - 1) for s in data["spans"]]
    return spans + [(b << 8, b << 8 | 0xFF) for b in CLOSED_BANKS]


def numbers(s: Span) -> tuple[int, int]:
    if s.sub is None:
        return s.first, s.last
    return s.bank << 8 | s.first, s.bank << 8 | s.last


def width(s: Span) -> int:
    return 8 * (s.last - s.first + 1)


def bit_numbers(text: str) -> list[int]:
    out = []
    for part in text.split(","):
        first, _, last = part.partition("-")
        out += range(int(first), int(last or first) + 1)
    return out


def parse(line: str) -> Row:
    cells = line.split("\t")
    if len(cells) != 6:
        raise DataError(f"a row needs 6 cells: {line}")
    where, bits, access, evidence, risk, text = cells
    spans = tuple(span(p) for p in where.split(","))
    risks = () if risk == "-" else tuple(risk.split(","))
    if access not in ACCESS:
        raise DataError(f"{where}: unknown access {access}")
    if evidence not in EVIDENCE:
        raise DataError(f"{where}: unknown evidence {evidence}")
    if set(risks) - set(RISKS):
        raise DataError(f"{where}: unknown risk {risk}")
    if bits != "-":
        if not re.fullmatch(r"\d+(-\d+)?(,\d+(-\d+)?)*", bits):
            raise DataError(f"{where}: bits are not a list of numbers: {bits}")
        if max(bit_numbers(bits)) >= width(spans[0]):
            raise DataError(f"{where}: bit {max(bit_numbers(bits))} is outside the register")
    if not text.strip() or "|" in text:
        raise DataError(f"{where}: no meaning, or a `|` in it")
    return Row(where, spans, bits, access, evidence, risks, text)


def block_of(s: Span) -> tuple[str, int]:
    """(page, position of the block on the page) of a span."""
    if s.sub == DIMMING:
        return "backlight", -1
    for page, (_, _, blocks) in PAGES.items():
        for n, (first, last, _) in enumerate(blocks):
            if first <= s.bank <= last:
                return page, n
    raise DataError(f"no page has bank 0x{s.bank:04x}")


def load(root: Path) -> list[Row]:
    rows = [parse(ln) for ln in (root / DATA).read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    closed, seen, areas = refused(root), {}, set()
    for r in rows:
        for s in r.spans:
            first, last = numbers(s)
            if first > last:
                raise DataError(f"{r.where}: the run ends before it starts")
            if any(first <= hi and last >= lo for lo, hi in closed):
                raise DataError(f"{r.where}: in a protected range")
            block_of(s)
            if r.area:
                if s.sub in areas:
                    raise DataError(f"{r.where}: the sub-bank has two rows")
                areas.add(s.sub)
                continue
            for key in s.keys():
                if key in seen:
                    raise DataError(f"{r.where}: a register that {seen[key]} has too")
                seen[key] = r.where
    return rows


def hexes(a: int, b: int, width_: int) -> str:
    return f"`0x{a:0{width_}X}`" if a == b else f"`0x{a:0{width_}X}`–`0x{b:0{width_}X}`"


def name_cell(r: Row) -> str:
    out = []
    for s in r.spans:
        if s.sub is None:
            out.append(hexes(s.first, s.last, 6 if s.first > 0xFFFF else 4))
        else:
            off = f"`{s.first:02X}`" if s.first == s.last else f"`{s.first:02X}`–`{s.last:02X}`"
            out.append(f"sub `{s.sub:02X}`, {off}")
    return "<br>".join(out)


def address_cell(r: Row) -> str:
    seen = dict.fromkeys(hexes(address(a), address(b), 8) for a, b in map(numbers, r.spans))
    return "<br>".join(seen)


def risk_cell(r: Row) -> str:
    return ", ".join(RISKS[k] for k in r.risk) or "?"


def table(rows: list[Row], understood: bool) -> str:
    head = ["Register", "Address", "Bits", "R/W", "What it does" if understood else "What is known",
            *(["How known"] if understood else []), "A wrong write can harm"]
    body = []
    for r in rows:
        cells = [name_cell(r), address_cell(r), "" if r.bits == "-" else r.bits, "" if r.access == "-" else r.access,
                 r.text, *([EVIDENCE[r.evidence]] if understood else []), risk_cell(r)]
        body.append(cells)
    lines = [head, ["---"] * len(head), *body]
    return "\n".join("| " + " | ".join(c or " " for c in row) + " |" for row in lines)


def bank_users(root: Path) -> list[tuple[int, int, list[str]]]:
    out = []
    for ln in (root / BANKS).read_text(encoding="utf-8").splitlines():
        if ln.startswith("0x"):
            cells = ln.split("\t")
            names = [] if cells[5] == "-" else cells[5].split(",")
            out.append((int(cells[0], 16), int(cells[1], 16), names))
    return out


def used_by(users: list[tuple[int, int, list[str]]], rows: list[Row]) -> str:
    banks = {s.bank for r in rows for s in r.spans}
    names: dict[str, None] = {}
    for first, last, who in users:
        if any(first <= b <= last for b in banks):
            names |= dict.fromkeys(who)
    if not names:
        return "Which other monitors' firmware uses these banks is not recorded."
    return ("Firmware of these monitors uses at least one of these banks: "
            + ", ".join(FAMILIES[n] for n in FAMILIES if n in names) + ".")


def bank_list(rows: list[Row]) -> str:
    banks = sorted({s.bank for r in rows for s in r.spans})
    return ("Bank " if len(banks) == 1 else "Banks ") + ", ".join(f"`0x{b:04X}`" for b in banks)


def counts(rows: list[Row]) -> tuple[int, int, int]:
    """Byte registers (with a meaning, not understood, unused copies) that the rows cover."""
    n = [0, 0, 0]
    for r in rows:
        if not r.area:
            n[2 if r.copy else r.evidence == "unknown"] += sum(len(s.keys()) for s in r.spans)
    return n[0], n[1], n[2]


def scaler_map(rows: list[Row]) -> list[str]:
    body = [[f"`{r.spans[0].sub:02X}`", r.text, EVIDENCE[r.evidence]] for r in rows if r.area]
    return ["## The scaler's sub-banks", "",
            "Most scaler registers are known only by their [sub-bank](../registers.md#sub-banks): the page of "
            "registers they stand in. This says what a page is for, not what each register in it does. Do not read a "
            "meaning for one register out of it.", "",
            docblocks.table(["Sub-bank", "What the page is for", "How known"], body), ""]


def group_page(root: Path, page: str, rows: list[Row]) -> str:
    title, _, blocks = PAGES[page]
    users = bank_users(root)
    mine = [r for r in rows if block_of(r.spans[0])[0] == page]
    groups: dict[str, list[Row]] = {}
    for r in sorted(mine, key=lambda r: (block_of(r.spans[0])[1], r.spans[0].bank, r.spans[0].sub or 0,
                                         r.spans[0].first)):
        if r.area:
            continue
        n = block_of(r.spans[0])[1]
        label = "Local dimming (scaler sub-bank `2E`)" if n < 0 else blocks[n][2]
        if page == "scaler" and r.spans[0].sub is not None and r.spans[0].bank == 0x102F:
            label = f"Scaler sub-bank {r.spans[0].sub:02X}"
        if not r.copy:
            groups.setdefault(label, []).append(r)

    out = [f"# Registers: {title}", "",
           "Part of the [register reference](../register-reference.md), from the Dell UP2718Q's firmware. The reference explains the columns and how sure each word is.", "",
           WARNING.format(registers="../registers.md"), ""]
    notes = {"pins": "What the pins are for on the board: [Pins, buses and outside parts](../pins.md).",
             "backlight": "How dimming works: [Backlight and dimming](../backlight.md).",
             "scaler": "What the picture blocks do: [Picture hardware](../picture-hardware.md) and "
                       "[Colour and HDR blocks](../colour.md).",
             "inputs": "The inputs as a whole: [Inputs, windows and USB](../inputs.md).",
             "system": "What sits where in memory: [Memory map](../memory.md).",
             "drawing": "How a program draws: [Drawing on the screen](../../osd/drawing.md).",
             "output": "The path to the panel: [Picture hardware](../picture-hardware.md)."}
    out += [notes[page], ""]
    if page == "backlight":
        out += ["The LED serial link's chip select, data and clock decide what reaches the LEDs. The firmware's limits "
                "on drive are [software only](../backlight.md#limits-and-heat).", ""]
    if page == "scaler":
        out += scaler_map(rows)
    understood = {k: [r for r in v if r.evidence != "unknown"] for k, v in groups.items()}
    unknown = {k: [r for r in v if r.evidence == "unknown"] for k, v in groups.items()}
    for label, found in understood.items():
        if found:
            out += [f"## {label.replace('`', '')}", "", f"{bank_list(found)}. {used_by(users, found)}", "",
                    table(found, True), ""]
    if any(unknown.values()):
        out += ["## Looked at, not understood", "",
                "The firmware's use of these was looked at, and what they do is still not known. Each line says only "
                "what was found, such as when the firmware touches them.", ""]
        for label, found in unknown.items():
            if found:
                out += [f"### {label.replace('`', '')}: not understood", "", table(found, False), ""]
    if copies := [r for r in mine if r.copy]:
        out += ["## Copies this monitor does not use", "",
                "The same code serves more ports or units than the Dell has. Some of these are still written at "
                "start-up, by code that sets all copies up alike. Their meaning is taken from the copy that is used.",
                "", table(copies, True), ""]
    return "\n".join(out).rstrip() + "\n"


def index_page(rows: list[Row]) -> str:
    registers = [r for r in rows if not r.area]
    pages, total = [], [0, 0, 0]
    for page, (title, _, _) in PAGES.items():
        mine = [r for r in registers if block_of(r.spans[0])[0] == page]
        found = counts(mine)
        total = [t + n for t, n in zip(total, found, strict=True)]
        banks = sorted({s.bank for r in mine for s in r.spans})
        pages.append([f"[{title}](register-reference/{page}.md)", ", ".join(f"`{x:04X}`" for x in banks),
                      *(f"{n:,}" for n in found)])
    pages.append(["**All**", "", *(f"**{n:,}**" for n in total)])
    weight = {k: sum(r.evidence == k for r in registers) for k in EVIDENCE}
    words = [
        ["Seen", "Measured on the monitor. No line here yet: no register was read or written by hand on a monitor. "
         "Some blocks were [changed on the monitor through their data](registers.md#how-much-is-understood)",
         weight["seen"]],
        ["Code", "The way the Dell's firmware uses the register shows what it is", weight["code"]],
        ["Emulator", "The firmware was seen doing it in this project's emulator. Not a test of the chip",
         weight["emulator"]],
        ["Inferred", "Fits what the firmware does, without proof. Many of these, above all for the video scaler and "
         "the 2D engine, were first found in driver code for a different MStar chip and then matched to this "
         "firmware", weight["inferred"]],
        ["Inferred (driver code)", "Driver code for a different MStar chip uses the same place; this firmware shows "
         "little more than that it writes or reads it", weight["driver"]],
        ["Not understood", "Looked at; meaning unknown", weight["unknown"]],
    ]
    out = [
        "# Register reference", "",
        "Look up a [register](../glossary.md) seen in a listing or a trace: what it does, which bits matter, and how "
        "sure that is. It covers the Dell UP2718Q's main processor, with some notes from its standby processor. How "
        "addresses work: [Registers](registers.md).", "",
        WARNING.format(registers="registers.md"), "",
        "## Looking up an address", "",
        "1. Take the address, such as `0xA0205E94`, and subtract `0xA0000000`. If the result is odd, add 1. Halve it: "
        "here `0x102F4A`, the register number.",
        "2. The top part is the bank (`0x102F`), the last two digits the byte offset (`4A`). Find the bank in "
        "[the table below](#where-to-look).",
        "3. Banks `0x102F` and `0x102B` show one page at a time, a sub-bank. The address alone does not say which: "
        "look for the last write to offset 0 before the access. Sub-banks `80` and above, and bank `0x102B`, are "
        "[copies for the second window](registers.md#sub-banks): a register there means what the same offset "
        "means in bank `0x102F`, sub-bank minus `80`.", "",
        "A listing made by a tool may show the register number (`0x102F4A`) in place of the address: firmware code "
        "passes that number to its read and write functions. In a traced write of two or four bytes, each byte is a "
        "register of its own here.", "",
        "Meanings of each instruction that touches these: [Instruction reference](instruction-reference.md).", "",
        "## The columns", "",
        "| Column | Meaning |", "|---|---|",
        "| Register | Register number, or sub-bank and offset for the scaler. A run of registers, or the same thing in "
        "several places, shares one line |",
        "| Address | The main processor's address |",
        "| Bits | The bits the meaning is about, counted from bit 0 of the first register of a run. Empty: not split "
        "into bits |",
        "| R/W | Whether the firmware reads (R) or writes (W) it. Not what the hardware allows |",
        "| A wrong write can harm | **hardware** (panel, LEDs, fan, supplies, clocks), **data** (flash, settings "
        "memory, memory in use), **hang**, picture, none known, or ? for unknown. A guide, not a safety rating |", "",
        "## How sure", "",
        docblocks.table(["Word", "Meaning", "Lines"], [[w, m, str(n)] for w, m, n in words]), "",
        "## Where to look", "",
        "One register is one byte. The counts are of registers that have a line of their own or in a run; for the "
        "scaler, each sub-bank's registers count apart. Some lines cover a whole group of registers with one "
        "meaning. Unused copies belong to ports the monitor does not have.", "",
        docblocks.table(["Page", "Banks", "With a meaning", "Looked at, not understood", "Unused copies"], pages), "",
        "## What is not listed", "",
        "* **Registers known only by their block.** A [count of the registers the firmware could touch]"
        "(registers.md#how-much-is-understood) found about 7,700 of these, mostly in the video scaler. For the "
        "scaler, [a table says what each sub-bank is for](register-reference/scaler.md#the-scalers-sub-banks). "
        "That count and the ones above do not add up to one total: they were made differently.",
        "* **Protected, not described:** copy protection, the secure processor and keys. Banks "
        + ", ".join(f"`0x{b:04X}`" for b in CLOSED_BANKS)
        + ", and the registers `0x100544`, `0x10054C` and `0x100E80`.",
        "* **The processor's own registers** are not hardware registers in this sense and are not here.",
        "* **Other monitors.** A bank that another monitor's firmware uses need not mean the same there, register by "
        "register.", "",
        "The data is one file, `scripts/register_meanings.tsv`; the pages are written from it by "
        "`scripts/gen_register_reference.py`.",
    ]
    return "\n".join(out).rstrip() + "\n"


def pages(root: Path) -> dict[Path, str]:
    rows = load(root)
    out = {root / INDEX: index_page(rows)}
    out |= {root / FOLDER / f"{p}.md": group_page(root, p, rows) for p in PAGES}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if a page is out of date")
    ap.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    wanted = pages(args.root)
    if not args.check:
        (args.root / FOLDER).mkdir(parents=True, exist_ok=True)
    return docblocks.finish(wanted, args.check, args.root, COMMAND)


if __name__ == "__main__":
    sys.exit(main())
