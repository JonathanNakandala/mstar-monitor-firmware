#!/usr/bin/env python3
"""Draw how the bits of an instruction are divided, for docs/chip/instruction-reference.md. Opens no device.

  poetry run python scripts/gen_instruction_layout.py           draw docs/chip/images/instruction-layout.svg
  poetry run python scripts/gen_instruction_layout.py --check   write nothing; exit 1 if the picture is out of date

Every bit comes from `compiler/isa/isa_facts.json`. An example here is only a name and the values of its operands: the bytes are
worked out from the data. `tests/test_instruction_layout.py` has them read back by the project's disassembler.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FACTS = REPO / "compiler/isa/isa_facts.json"
CONFIDENCE = REPO / "emulator-rs/data/isa/aeon_r2_confidence.json"
PICTURE = REPO / "docs/chip/images/instruction-layout.svg"

# A name, the value of each operand in printed order (memory: offset, base register; target: distance), and what it does.
EXAMPLES = (("bt.add", (4, 3), "add r3 to r4"),
            ("bt.addi", (3, -1), "take 1 from r3"),
            ("bn.add", (4, 5, 3), "r4 = r5 + r3"),
            ("bn.lhz", (5, (6, 4)), "load 16 bits from the address r4 + 6"),
            ("bn.beqi", (3, 0, 18), "if r3 is 0, go 18 bytes on"),
            ("bg.movhi", (3, 0x2E), "put 0x2E into the upper half of r3"),
            ("bg.lwz", (6, (0x1234, 4)), "load 32 bits from the address r4 + 0x1234"),
            ("bg.beqi", (3, 5, -40), "if r3 is 5, go 40 bytes back"),
            ("bg.jal", (0x1000,), "call the function 0x1000 bytes on"))
FIXED, REGISTER, CONSTANT, DISTANCE, ZERO = "#d9d9d9", "#9dc3f5", "#f9cf66", "#8fd9c8", "#ffffff"
MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'
CELL = 22


def svg_module():
    spec = importlib.util.spec_from_file_location("layout_svg", REPO / "calibration/tables/svg.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def need(ok: bool, words: str) -> None:
    if not ok:
        raise SystemExit(f"error: {words}")


def load() -> tuple[dict[str, dict], dict[str, dict]]:
    forms = {f["mnemonic"]: f for f in json.loads(FACTS.read_text(encoding="utf-8"))["forms"]}
    sure = {f["mnemonic"]: f["evidence"] for f in json.loads(CONFIDENCE.read_text(encoding="utf-8"))["forms"] if f["source"] == "isa_facts"}
    for name, form in forms.items():
        need(len(form["pattern"]) == 8 * form["length"], f"{name}: the pattern does not fill {form['length']} bytes")
    return forms, sure


def lengths(forms: dict[str, dict]) -> dict[str, int]:
    """{"0": 3, "100": 2, ...}: the shortest first bits that settle the length for every known form."""
    out: dict[str, int] = {}

    def split(start: str) -> None:
        def fits(pattern: str) -> bool:
            return all(p == s or p not in "01" for p, s in zip(pattern, start))

        found = {f["length"] for f in forms.values() if fits(f["pattern"])}
        need(len(start) <= 8, f"the first byte {start} does not settle the length")
        if len(found) == 1:
            out[start] = found.pop()
        elif found:
            split(start + "0")
            split(start + "1")

    split("0")
    split("1")
    return out


def confirmed(evidence: dict) -> bool:
    """Run by the Dell's program in the emulator or compared with the vendor's simulator, and no source disagrees."""
    return bool(evidence["executed_encodings"] or evidence["simulator_agree"]) and not evidence["simulator_disagree"] \
        and evidence["map_status"] == "identical"


def parts(form: dict, values: tuple) -> tuple[int, dict[str, tuple[str, str]], str]:
    """The instruction word, {field: (fill, words below)} and the operands as a listing shows them."""
    word, told, shown = int(form["fixed_value"], 16), {}, []

    def put(field: str, number: int, signed: bool, fill: str, words: str) -> None:
        nonlocal word
        bits = form["fields"][field]["bits"]
        low, high = (-(1 << len(bits) - 1), (1 << len(bits) - 1) - 1) if signed else (0, (1 << len(bits)) - 1)
        need(low <= number <= high, f"{form['mnemonic']}: {number} does not fit into {len(bits)} bits")
        for i, place in enumerate(reversed(bits)):
            word |= (number >> i & 1) << place
        told[field] = (fill, words)

    def scaled(value: int, op: dict) -> tuple[int, str]:
        need(value % (1 << op["shift"]) == 0, f"{form['mnemonic']}: {value} is not a multiple of {1 << op['shift']}")
        stored = value >> op["shift"]
        return stored, f" = {stored} × {1 << op['shift']}" if op["shift"] else ""

    need(len(values) == len(form["operands"]), f"{form['mnemonic']}: {len(form['operands'])} operands expected")
    for op, value in zip(form["operands"], values):
        if op["kind"] == "reg":
            put(op["field"], value, False, REGISTER, f"{op['text']} = r{value}")
            shown.append(f"r{value}")
        elif op["kind"] == "mem":
            offset, base = value
            stored, times = scaled(offset, op)
            put("A", base, False, REGISTER, f"rA = r{base}")
            put(op["field"], stored, op["signed"], CONSTANT, f"offset {offset:#x}{times}")
            shown.append(f"{offset:#x}(r{base})")
        else:
            stored, times = scaled(value, op)
            fill, words = (CONSTANT, "k") if op["kind"] == "imm" else (DISTANCE, "distance")
            put(op["field"], stored, op["signed"], fill, f"{words} = {value}{times}" + (f" ({value:#x})" if abs(value) > 9 else ""))
            shown.append(f"{value:#x}" if op["kind"] == "imm" else "target")
    need(set(told) == set(form["fields"]), f"{form['mnemonic']}: a field without an operand")
    return word, told, ",".join(shown)


def example(form: dict, values: tuple) -> bytes:
    return parts(form, values)[0].to_bytes(form["length"], "big")


def runs(pattern: str) -> list[tuple[int, int, str]]:
    """(first column, number of bits, letter) of each stretch; the fixed bits 0 and 1 count as one letter, F."""
    out: list[tuple[int, int, str]] = []
    for i, c in enumerate("F" if c in "01" else c for c in pattern):
        if out and out[-1][2] == c:
            out[-1] = (out[-1][0], out[-1][1] + 1, c)
        else:
            out.append((i, 1, c))
    return out


def picture() -> str:
    S = svg_module()
    forms, sure = load()
    s = S.Svg(760, 1254, "How the bits of AEON instructions are divided")

    def mono(x, y, words, size=14, anchor="start", weight="normal", fill=S.INK):
        s.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" font-weight="{weight}" {MONO}>'
                       f'{words}</text>')

    s.text(16, 28, "How the bits of an instruction are divided", size=18, weight="600")
    s.text(16, 48, "Main processor, AEON R2. Bits are drawn from the most significant, at the left. The first byte in memory is at the left too.",
           size=13, fill=S.SOFT)

    s.text(16, 82, "The first bits give the length", size=15, weight="600")
    x = 16
    for start, size in sorted(lengths(forms).items(), key=lambda kv: (kv[1], kv[0])):
        for i, bit in enumerate(start):
            s.rect(x + i * CELL, 94, CELL, 24, FIXED, "#5c5c5c")
            mono(x + (i + 0.5) * CELL, 111, bit, anchor="middle")
        x += len(start) * CELL
        s.text(x + 6, 111, f"... {size} bytes", size=14)
        x += 110
    s.text(16, 138, f"True for all {len(forms)} known forms (from the instruction table).", size=13, fill=S.SOFT)

    x = 16
    for fill, words in ((FIXED, "fixed: which instruction"), (REGISTER, "register"), (CONSTANT, "constant"), (DISTANCE, "distance to the target"),
                        (ZERO, "must be 0")):
        s.rect(x, 156, 16, 14, fill, "#5c5c5c")
        s.text(x + 21, 168, words, size=13)
        x += 40 + round(len(words) * 6.8)

    y, before = 190, 0
    for name, values, meaning in EXAMPLES:
        need(name in forms, f"no instruction is called {name}")
        form = forms[name]
        if form["length"] != before:
            before = form["length"]
            y += 22
            s.text(16, y, f"{8 * before} bits, {before} bytes", size=15, weight="600")
            y += 12
        word, told, operands = parts(form, values)
        raw = word.to_bytes(before, "big")
        y += 16
        mono(16, y, f"{name} {operands}", 14, weight="600")
        s.text(16 + 8.6 * (len(name) + len(operands) + 1) + 14, y, meaning + ("" if confirmed(sure[name]) else ". FIELDS NOT CONFIRMED"), size=13, fill=S.SOFT)
        y += 8
        bits = f"{word:0{8 * before}b}"
        for first, many, letter in runs(form["pattern"]):
            fill, words = (FIXED, "") if letter == "F" else (ZERO, "") if letter in "-." else told[letter]
            s.rect(16 + first * CELL, y, many * CELL, 24, fill, "#5c5c5c")
            for i in range(first, first + many):
                mono(16 + (i + 0.5) * CELL, y + 17, bits[i], anchor="middle")
            if words:
                s.text(16 + (first + many / 2) * CELL, y + 39, words, size=13, anchor="middle")
        for n, byte in enumerate(raw):  # the bytes in memory, below the fields
            left = 16 + 8 * n * CELL
            s.path([(left + 2, y + 46), (left + 2, y + 50), (left + 8 * CELL - 2, y + 50), (left + 8 * CELL - 2, y + 46)], "#5c5c5c", 1)
            mono(left + 4 * CELL, y + 65, f"{byte:02X}", 13, "middle")
        y += 76
    s.text(16, y + 14, "Bottom line of each: the bytes as they are in memory. The examples are made up, not taken from a firmware.", size=13, fill=S.SOFT)
    s.text(16, y + 32, "Negative constants are stored as two's complement: all ones is -1. A distance counts from the start of the branch.", size=13, fill=S.SOFT)
    need(y + 40 <= 1254, "the picture is too low for its examples")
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
