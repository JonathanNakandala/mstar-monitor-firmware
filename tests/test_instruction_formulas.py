"""The formulas of docs/chip/instruction-reference.md match what the emulator does.

Needs a built emulator (EMU_BIN, or emulator-rs/target/release/emu) and is skipped without one. With
LLVM_BIN (the folder of the project's llvm-mc) the examples are also assembled and read back.
"""

import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import gen_instruction_reference as gen  # noqa: E402

M32 = 0xFFFFFFFF
CODE, BUFFER = 0xB0000000, 0x02000000  # where `emu insn-run` puts the instruction and the memory
DATA = BUFFER + 0x100
PATTERN = bytes((i * 37 + 0x8B) & 0xFF for i in range(0x200))
EDGES = [0, 1, 2, 31, 32, 33, 0x7F, 0x80, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x80000000, 0x80000001,
         0xFFFF7FFF, 0xFFFF8000, 0xFFFFFFFF, 0x12345678, 0xDEADBEEF]


def signed(x: int) -> int:
    return (x & M32) - ((x & 0x80000000) << 1)


def quotient(a: int, b: int) -> int:
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


HELPERS = {
    "signed": signed, "u32": lambda k: k & M32, "quotient": quotient,
    "sext": lambda x, bits: (x & (1 << bits) - 1) - ((x & 1 << bits - 1) << 1),
    "ror": lambda x, n: (x >> n | x << (32 - n)) & M32,
    "first_one": lambda x: (x & -x).bit_length(), "leading_zeros": lambda x: 32 - x.bit_length(),
    "fits_signed": lambda x: -0x80000000 <= x <= 0x7FFFFFFF,
}


class Memory:
    def __init__(self, data: bytearray, size: int):
        self.data, self.size = data, size

    def __getitem__(self, address: int) -> int:
        at = address - BUFFER & M32
        assert at + self.size <= len(self.data)
        return int.from_bytes(self.data[at:at + self.size], "little")

    def __setitem__(self, address: int, value: int) -> None:
        at = address - BUFFER & M32
        assert at + self.size <= len(self.data)
        self.data[at:at + self.size] = (value & (1 << 8 * self.size) - 1).to_bytes(self.size, "little")


class Names(dict):
    """The variables of a formula; remembers which ones it wrote."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.written: set[str] = set()

    def __setitem__(self, key, value):
        self.written.add(key)
        super().__setitem__(key, value)


def window(memory: bytearray, access: int) -> str:
    return memory[access - 16 - BUFFER:access + 20 - BUFFER].hex() if access else "-"


class Case:
    """One run of one instruction: `values` are the operands by their page names (register numbers for registers)."""

    def __init__(self, form: dict, formula: str, values: dict, regs: dict, f: int = 0, cy: int = 0, high: int = 0x5A5A5A5A):
        self.form, self.formula, self.values, self.f, self.cy, self.high = form, formula, values, f, cy, high
        self.regs = {n: v & M32 for n, v in regs.items()}
        self.access = 0
        if "off(rA)" in values:
            self.access = self.regs.get(values["base"], 0) + values["off(rA)"] & M32

    def encoding(self) -> bytes:
        word = int(self.form["fixed_value"], 16)
        for name, op in gen.operand_names(self.form):
            fields = [(op["field"], self.values[name] >> op.get("shift", 0))]
            if op["kind"] == "mem":
                fields.append(("A", self.values["base"]))
            for letter, value in fields:
                bits = self.form["fields"][letter]["bits"]
                for i, place in enumerate(bits):
                    word |= (value >> (len(bits) - 1 - i) & 1) << place
        return word.to_bytes(self.form["length"], "big")

    def text(self) -> str:
        """What a disassembler prints for it."""
        def number(v: int) -> str:
            return f"-{-v:#x}" if v < 0 else f"{v:#x}"

        out = []
        for name, op in gen.operand_names(self.form):
            v = self.values[name]
            out.append({"reg": f"r{v}", "mem": f"{number(v)}(r{self.values.get('base')})",
                        "target": f"{CODE + v & M32:x}"}.get(op["kind"], number(v)))
        return f"{self.form['mnemonic']} {','.join(out)}".strip()

    def line(self, number: int) -> str:
        regs = ",".join(f"{n}={v:x}" for n, v in self.regs.items()) or "-"
        return f"{number}\t{self.encoding().hex()}\t{regs}\t{self.f}\t{self.cy}\t{self.access:x}\tspr2808={self.high:x}"

    def expected(self) -> dict:
        memory = bytearray(PATTERN)
        special = Names({0x2808: self.high, 0x11: 1 | self.f << 9 | self.cy << 10})
        names = Names(flag=bool(self.f), carry=self.cy, overflow=0, pc=CODE, next=CODE + self.form["length"], special=special,
                      mem8=Memory(memory, 1), mem16=Memory(memory, 2), mem32=Memory(memory, 4))
        for name, op in gen.operand_names(self.form):
            v = self.values[name]
            if op["kind"] == "reg":
                dict.__setitem__(names, name, self.regs.get(v, 0))
            elif op["kind"] == "target":
                dict.__setitem__(names, "target", CODE + v & M32)
            else:
                dict.__setitem__(names, "off" if op["kind"] == "mem" else name, v)
        if "off(rA)" in self.values:
            dict.__setitem__(names, "rA", self.regs.get(self.values["base"], 0))
        if self.form["mnemonic"] in ("bg.mfspr", "bg.mtspr") and self.values["rA"] == 0:
            dict.__setitem__(names, "rA", 0)
        status, regs = "ok", dict(self.regs)
        try:
            for statement in filter(None, (s.strip() for s in self.formula.split(";"))):
                exec(statement, dict(HELPERS), names)
        except ZeroDivisionError:
            status, names.written = "err:Stuck", set()
        for name, number in (("rD", self.values.get("rD")), ("r9", 9)):
            if name in names.written:
                regs[number] = names[name] & M32
        f, cy, ov = (int(names[n]) for n in ("flag", "carry", "overflow"))
        if 0x11 in special.written:
            f, cy = special[0x11] >> 9 & 1, special[0x11] >> 10 & 1
        pc = names["pc"] if "pc" in names.written else CODE + self.form["length"] if status == "ok" else CODE
        changed = {n: v for n, v in regs.items() if v != self.regs.get(n, 0)}
        return {"status": status, "text": self.text(), "changed": changed, "flags": (f, cy, ov),
                "high": special[0x2808] & M32, "window": window(memory, self.access), "pc": pc & M32}


def cases(form: dict, formula: str) -> list[Case]:
    """Edge values of every constant and register, with each value of the flag and the carry."""
    rng = random.Random(form["mnemonic"])
    ops = gen.operand_names(form)
    constants = {}
    for name, op in ops:
        if op["kind"] in ("imm", "mem", "target"):
            low, high, step = gen.limits(form, op)
            constants[name] = sorted({v for v in (low, high, 0, step, -step, low + step, high - step, 8 * step) if low <= v <= high})
    out = []
    for i in range(160):
        values = {n: (v[i % len(v)] if i < 2 * len(v) else rng.choice(v)) for n, v in constants.items()}
        numbers = {"rD": 3, "rA": 4, "rB": 5, "base": 4}
        if i % 7 == 3:
            numbers["rD"] = 4  # the result goes over an input
        if i % 11 == 5:
            numbers["rB"] = 4  # both inputs are one register
        values |= {n: numbers[n] for n, op in ops if op["kind"] == "reg"}
        near = [v + d & M32 for n, v in values.items() if n in constants for d in (-1, 0, 1)] + [0xFFFF7FFF, 0xFFFF7FFE]
        a = EDGES[i % len(EDGES)] if i < len(EDGES) else rng.choice(EDGES + near + [rng.getrandbits(32)])
        b = a if i % 5 == 0 else EDGES[(i * 8) % len(EDGES)] if i % 2 else rng.getrandbits(32)
        regs = {numbers["rD"]: rng.getrandbits(32), 9: rng.getrandbits(32)} | {numbers["rB"]: b} | {numbers["rA"]: a}
        if "off(rA)" in values:
            values["base"] = numbers["base"]
            regs[4] = DATA + 4 * (i % 8) - values["off(rA)"]
        out.append(Case(form, formula, values, regs, f=i // 2 % 2, cy=i % 2))
    return out


def special_cases(form: dict, formula: str) -> list[Case]:
    """Special registers: only number 0x2808 (reached through a register) and 0x11 (through r0) can be seen."""
    out = []
    for i, v in enumerate(EDGES):
        for number, base, k in ((4, 0x2800, 8), (0, 0x12345, 0x11)):
            if form["mnemonic"] == "bg.mfspr":
                out.append(Case(form, formula, {"rD": 3, "rA": number, "k": k}, {number: base}, i % 2, i // 2 % 2, high=v))
            else:
                value = v if k == 8 else 1 | (i % 4) << 9  # the status register: only F and CY
                out.append(Case(form, formula, {"rA": number, "rB": 5, "k": k}, {number: base, 5: value}, i % 2, 0))
    return out


def all_cases() -> dict[str, list[Case]]:
    d = gen.load(REPO)
    out = {}
    for row in d["meanings"]["row"]:
        for name in row["forms"]:
            formula = row.get("other", {}).get(name, row["formula"])
            make = special_cases if name in ("bg.mfspr", "bg.mtspr") else cases
            out[name] = make(d["forms"][name], formula)
    return out


def emulator() -> Path:
    emu = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
    if not emu.is_file():
        pytest.skip("the emulator is not built")
    return emu


def insn_run(tmp_path: Path, lines: list[str]) -> list[dict]:
    (tmp_path / "pattern.bin").write_bytes(PATTERN)
    (tmp_path / "cases.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = subprocess.run([emulator(), "insn-run", tmp_path / "cases.tsv", "--pattern", tmp_path / "pattern.bin"],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    out = []
    for line in r.stdout.splitlines():
        _, status, _, text, changed, flags, high, seen, pc = line.split("\t")
        out.append({"status": status, "text": " ".join(text.split()), "flags": tuple(int(x) for x in flags.split()),
                    "changed": {} if changed == "-" else {int(n): int(v, 16) for n, v in (c.split("=") for c in changed.split())},
                    "high": int(high, 16), "window": seen, "pc": int(pc, 16)})
    assert len(out) == len(lines)
    return out


@pytest.mark.slow
def test_formulas_match_the_emulator(tmp_path: Path) -> None:
    every = [c for found in all_cases().values() for c in found]
    wrong: dict[str, str] = {}
    for case, got in zip(every, insn_run(tmp_path, [c.line(i) for i, c in enumerate(every)])):
        want = case.expected()
        if got != want:
            differ = {k: (want[k], got[k]) for k in want if want[k] != got[k]}
            wrong.setdefault(case.form["mnemonic"], f"{case.text()} {case.regs}: (page, emulator) {differ}")
    assert not wrong, "\n".join(wrong.values())


@pytest.mark.slow
def test_stepped_over_instructions_change_nothing(tmp_path: Path) -> None:
    d = gen.load(REPO)
    words = [int(d["forms"][n]["fixed_value"], 16).to_bytes(d["forms"][n]["length"], "big").hex() for n in d["meanings"]["nothing"]]
    for got in insn_run(tmp_path, [f"{i}\t{w}\t3=1,4=2\t1\t1\t0\t-" for i, w in enumerate(words)]):
        assert (got["status"], got["changed"], got["flags"]) == ("ok", {}, (1, 1, 0)), got


@pytest.mark.slow
def test_r0_is_not_forced_to_zero(tmp_path: Path) -> None:
    """The page says so under its traps: `bt.movi r0,5`."""
    assert insn_run(tmp_path, ["0\t9805\t-\t0\t0\t0\t-"])[0]["changed"] == {0: 5}


@pytest.mark.slow
def test_examples_assemble_and_read_back(tmp_path: Path) -> None:
    if not os.environ.get("LLVM_BIN"):
        pytest.skip("LLVM_BIN is not set")
    llvm = Path(os.environ["LLVM_BIN"])
    d = gen.load(REPO)
    picked = [c for found in all_cases().values() for c in found[:6]]
    source, offset, dumped = [], 0, []
    for c in picked:
        text = c.text()
        if "target" in c.values:  # the assembler takes a distance from here; the printed target is an address
            text = text.rsplit(",", 1)[0] + "," if "," in text else text.split()[0] + " "
            source.append(f"{text}.{c.values['target']:+d}")
            dumped.append(f"{text}0x{offset + c.values['target'] & M32:x}")
        else:
            source.append(text)
            dumped.append(text)
        offset += c.form["length"]
    (tmp_path / "a.s").write_text("\n".join(source) + "\n", encoding="utf-8")
    banned = [f"-aeon-allow-banned={n}" for n in all_cases() if d["conf"][n]["ban"]]
    r = subprocess.run([llvm / "llvm-mc", "-triple=aeon", "-aeon-board=dell-up2718q", "-aeon-allow-unconfirmed=T3", *banned,
                        "-filetype=obj", tmp_path / "a.s", "-o", tmp_path / "a.o"], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    r = subprocess.run([llvm / "llvm-objdump", "-d", tmp_path / "a.o"], capture_output=True, text=True, timeout=300, check=True)
    lines = [ln.split("\t") for ln in r.stdout.splitlines() if "\t" in ln and ln.startswith(" ")]
    assert len(lines) == len(picked)
    for case, want, ln in zip(picked, dumped, lines):
        got_bytes = ln[0].split(":")[1].replace(" ", "")
        assert (got_bytes, " ".join(" ".join(ln[1:]).split())) == (case.encoding().hex(), want)
