"""Does my C do the same as the original routine? Runs both in the emulator on the same random inputs.

    poetry run python pm8051/pm_compare.py pm8051/examples/compare/case.toml
    poetry run python pm8051/pm_compare.py my-case.toml --pm private/pm

Compared, for each input: every xdata read and write and every write to P2, in order; every call of a stubbed routine
with its arguments; the result; the stack pointer; the final P2; the internal bytes named under `keep`.
Needs SDCC and the emulator library. Only runs programs in memory; writes nothing but the build of your C, in out/pm8051/.
"""

import argparse
import random
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pmfolder
from mcu8051 import ACC, DPH, DPL, IRAM, P2, PSW, ROOT, SP, B, Mcu, McuError
from sdcc8051 import XRAM, XRAM_SIZE, BuildError, build

BACK = 0xFFFD  # the return address of a tested routine: never executed, marks "it returned"
SDCC_REGISTERS = (DPL, DPH, B, ACC)  # SDCC's first argument and its result, least significant byte first
CARRY = 0x80


class CaseError(RuntimeError):
    pass


@dataclass
class Case:
    folder: Path
    at: int
    args: list[str]
    returns: str
    source: Path
    function: str
    bank: int = 0
    asm: Path | None = None
    code: int = 0xC000  # where your C goes
    xram: int = XRAM
    stack: int = 0x80
    keep: list[int] = field(default_factory=list)
    values: dict[int, list[int]] = field(default_factory=dict)
    ram: dict[int, list[int]] = field(default_factory=dict)
    stubs: dict[int, dict] = field(default_factory=dict)


def load_case(path: Path) -> Case:
    try:
        doc = tomllib.loads(path.read_text())
        original, mine, folder = doc["original"], doc["mine"], path.resolve().parent
        numbers = {name: {int(k, 0): v for k, v in doc.get(name, {}).items()} for name in ("values", "ram", "stubs")}
        case = Case(folder, original["at"], original.get("args", []), original.get("returns", "none"),
                    folder / mine["source"], mine["function"], bank=original.get("bank", 0),
                    asm=folder / original["asm"] if "asm" in original else None,
                    keep=original.get("keep", []), stack=original.get("stack", 0x80),
                    code=mine.get("code", 0xC000), xram=mine.get("xram", XRAM), **numbers)
    except (OSError, tomllib.TOMLDecodeError, KeyError, ValueError) as e:
        raise CaseError(f"{path}: {type(e).__name__}: {e}") from e
    for text in case.args + [case.returns] + [a for s in case.stubs.values() for a in s.get("args", []) + [s.get("returns", "none")]]:
        place(text)
    return case


def place(text: str) -> list[int]:
    """"R6R7" or "0x70 0x71" to internal addresses, most significant first. "C" and "none" have none."""
    if text in ("C", "none"):
        return []
    try:
        where = [int(p, 0) for p in text.split()] if text.startswith("0x") else [int(p) for p in text.removeprefix("R").split("R")]
    except ValueError:
        where = []
    if not 1 <= len(where) <= 4 or max(where) > 255 or (text.startswith("R") and max(where) > 7):
        raise CaseError(f"{text!r} is not a place: use R7, R6R7, R4R5R6R7, addresses such as \"0x70 0x71\", C or none")
    return where


class World:
    """The registers and memory behind xdata: random for each input, the same for both sides, and a written value stays."""

    def __init__(self, seed: int, values: dict[int, list[int]]) -> None:
        self.seed, self.values, self.memory = seed, values, {}

    def read(self, address: int) -> int:
        if address not in self.memory:
            r = random.Random(self.seed << 16 | address)
            usual = self.values.get(address)
            self.memory[address] = r.choice(usual) if usual and r.random() < 0.9 else r.randrange(256)
        return self.memory[address]

    def write(self, address: int, value: int) -> None:
        self.memory[address] = value


@dataclass
class Outcome:
    seen: list | None  # None: it did not return within the budget
    written: set[int]


class Side:
    """One of the two routines, ready to run on any input."""

    def __init__(self, case: Case, images: list[bytes], entry: int, sdcc_args: list[int | None] | None) -> None:
        self.case, self.entry, self.sdcc_args = case, entry, sdcc_args
        self.mcu = Mcu(*images)
        self.mcu.serve_xdata(lambda a: self.world.read(a), lambda a, v: self.world.write(a, v))
        self.mcu.record(P2)

    def prepare(self, seed: int) -> None:
        case, m, r = self.case, self.mcu, random.Random(seed)
        self.world = World(seed, case.values)
        ram = bytearray(r.randbytes(256))
        for address, usual in case.ram.items():
            ram[address] = r.choice(usual)
        m.write(IRAM, 0, bytes(ram))
        for register in (ACC, B, DPL, DPH):
            m.set_sfr(register, r.randrange(256))
        m.set_sfr(PSW, r.choice((0, CARRY)))
        m.set_sfr(P2, 0)
        m.set_sfr(SP, case.stack)
        m.bank = case.bank
        for n, text in enumerate(case.args):
            where = place(text)
            value = bytes(r.choice((0, 1, 255, r.randrange(256))) for _ in where)
            for address, byte in zip(where, value):
                m.write(IRAM, address, bytes([byte]))
            if self.sdcc_args is None:
                continue
            if n == 0:
                for register, byte in zip(SDCC_REGISTERS, reversed(value)):
                    m.set_sfr(register, byte)
            else:
                for offset, byte in enumerate(reversed(value)):
                    self.world.memory[self.sdcc_args[n] + offset] = byte

    def _registers(self, where: list[int]) -> tuple[int, ...]:
        return tuple(self.mcu.read(IRAM, a)[0] for a in where)

    def _stub(self, seed: int, number: int, address: int) -> tuple:
        """Note a call of a stubbed routine and return from it with a random result, the same one on both sides."""
        m, stub = self.mcu, self.case.stubs[address]
        call = ("call", address, *(self._registers(place(a)) for a in stub.get("args", [])))
        r, returns = random.Random(f"{seed} {number}"), stub.get("returns", "none")
        for a in place(returns):
            m.write(IRAM, a, r.randbytes(1))
        if returns == "C":
            m.set_sfr(PSW, m.sfr(PSW) & ~CARRY | r.choice((0, CARRY)))
        top = m.sfr(SP)
        m.pc = m.read(IRAM, top)[0] << 8 | m.read(IRAM, top - 1 & 0xFF)[0]
        m.set_sfr(SP, top - 2 & 0xFF)
        return call

    def _events(self) -> list:
        own = range(self.case.xram, self.case.xram + XRAM_SIZE)
        events = self.mcu.recorded()
        if self.sdcc_args is None:
            if any(kind != "sfr" and a in own for kind, a, _ in events):
                raise CaseError(f"the original uses xdata {own.start:#06x} to {own.stop - 1:#06x}, where your variables are. Set `xram`")
            return events
        return [e for e in events if e[0] == "sfr" or e[1] not in own]

    def run(self, seed: int, budget: int) -> Outcome:
        self.prepare(seed)
        m, seen, stops = self.mcu, [], [BACK, *self.case.stubs]
        m.recorded(), m.iram_written()
        m.call(self.entry, BACK)
        while m.run_to(stops, budget):
            seen += self._events()
            if m.pc == BACK:
                break
            seen.append(self._stub(seed, len(seen), m.pc))
        else:
            m.recorded()
            return Outcome(None, set())
        returns = self.case.returns
        if returns == "C":
            result = m.sfr(PSW) >> 7
        elif self.sdcc_args is None:
            result = self._registers(place(returns))
        else:
            result = tuple(m.sfr(s) for s in reversed(SDCC_REGISTERS[: len(place(returns))]))
        seen += [("result", result), ("stack", m.sfr(SP)), ("P2", m.sfr(P2)),
                 ("kept", {a: m.read(IRAM, a)[0] for a in self.case.keep})]
        return Outcome(seen, m.iram_written())


def sides(case: Case, pm: Path | None, out: Path, dump: Path | None = None) -> tuple[Side, Side]:
    made = build([case.source], out / "mine", code=case.code, xram=case.xram, whole_program=False)
    entry = made.functions.get(f"_{case.function}")
    if entry is None:
        raise CaseError(f"{case.source.name} has no function {case.function} (or it is static)")
    parameters = [None] + [made.symbols.get(f"_{case.function}_PARM_{n + 1}") for n in range(1, len(case.args))]
    if None in parameters[1:]:
        raise CaseError(f"{case.function} takes fewer arguments than the case lists")
    if case.asm:
        first = build([case.asm], out / "original", whole_program=False)
        end = first.base + len(first.code)
        code = first.code.rjust(end, b"\xff").ljust(0x10000, b"\xff")
        program = pmfolder.Program((pmfolder.Bank(0, code, end, (), code),), 0, "")
    elif pm:
        program = pmfolder.load(pm, dump)
    else:
        raise CaseError("say where your extracted standby program is, with --pm")
    bank = program.bank(case.bank)
    if bank.closed(case.at):
        raise CaseError(f"{case.at:#06x} is in or beside a masked range")
    if not bank.free(made.base, len(made.code)):
        raise CaseError(f"your {len(made.code)} bytes do not fit at {made.base:#06x}: that is not blank. Set `code`")
    images = program.images({case.bank: {made.base: made.code}})
    return Side(case, images, case.at, None), Side(case, images, entry, parameters)


def compare(case: Case, pm: Path | None, out: Path, runs: int, budget: int = 400_000,
            dump: Path | None = None) -> tuple[Counter, str, set[int]]:
    """(how many of each verdict, the first difference as text, internal bytes the original changed)."""
    original, mine = sides(case, pm, out, dump)
    count, first, scratch = Counter(), "", set()
    for seed in range(runs):
        a, b = original.run(seed, budget), mine.run(seed, budget)
        scratch |= a.written
        if a.seen is None and b.seen is None:
            count["neither returned"] += 1
        elif a.seen == b.seen:
            count["same"] += 1
        else:
            count["different"] += 1
            first = first or explain(seed, a.seen, b.seen)
    return count, first, scratch


def _text(event) -> str:
    if event is None:
        return "nothing more"
    name, *rest = event
    if name == "kept":
        rest = [f"{a:02X}={v:#04x}" for a, v in rest[0].items()]
    flat = [v for r in rest for v in (r if isinstance(r, tuple) else (r,))]
    return " ".join([name, *(f"{v:#04x}" if isinstance(v, int) else v for v in flat)])


def explain(seed: int, a: list | None, b: list | None) -> str:
    if a is None or b is None:
        return f"input {seed}: {'the original' if a is None else 'your C'} did not return, the other one did"
    n = next(i for i in range(max(len(a), len(b))) if a[i : i + 1] != b[i : i + 1])
    left, right = (_text(side[n] if n < len(side) else None) for side in (a, b))
    return f"input {seed}, step {n + 1}:\n  original  {left}\n  your C    {right}"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("case", type=Path)
    p.add_argument("--pm", type=Path, help="folder made by `mstarfw pm extract`")
    p.add_argument("--dump", type=Path, help="the dump itself: needed if the routine calls into bank 1")
    p.add_argument("--runs", type=int, default=1000, help="how many inputs (default 1000)")
    p.add_argument("--budget", type=int, default=400_000, help="instructions before a run counts as not returning")
    p.add_argument("--out", type=Path, default=ROOT / "out/pm8051", help="where the build of your C goes")
    a = p.parse_args()
    try:
        case = load_case(a.case)
        count, first, scratch = compare(case, a.pm, a.out / a.case.stem, a.runs, a.budget, a.dump)
    except (CaseError, BuildError, McuError, pmfolder.FolderError) as e:
        print(e, file=sys.stderr)
        return 2
    print(", ".join(f"{n} {verdict}" for verdict, n in count.items()))
    if first:
        print(f"first difference: {first}")
    stack = range(case.stack + 1, 256)
    silent = sorted(scratch - set(range(8)) - set(stack) - set(case.keep))
    if silent:
        print("the original also changed these internal bytes, which are NOT compared (list them under `keep` if they matter): "
              + " ".join(f"{b:02X}" for b in silent))
    if count["neither returned"]:
        print("a run that did not return proves nothing: use `values` to give it registers that let it finish, or `stubs`")
    return 0 if count["same"] and not count["different"] else 1


if __name__ == "__main__":
    sys.exit(main())
