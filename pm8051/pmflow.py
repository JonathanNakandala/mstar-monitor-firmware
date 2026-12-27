"""Finds the functions of an extracted standby program by following its jumps and calls from the reset and interrupt entries.

Two things cannot be read off a single instruction. Both are settled by running the program's own helper in the emulator:

  far calls    `mov dptr,#target` followed by a jump to a *stub* that switches the bank. Which bank: run the stub, see where it ends up
  data after a call    the compiler's helpers for `switch` and for constants find data behind the call and go on after it.
                       Where: call the helper with every value from 0 to 255 and see where it returns to

What this misses: `switch` values above 255, code reached only through a computed address, and what is masked. So "not found" does
not mean "not there".
"""

from dataclasses import dataclass, field

from disasm8051 import Instruction, decode
from mcu8051 import ACC, DPH, DPL, IRAM, SFR, SP, Mcu, McuError
from pmfolder import Program

VECTORS = range(0x03, 0x63, 8)
POPS_RETURN_ADDRESS = b"\xd0\x83\xd0\x82"  # pop dph, pop dpl: the helper reads what stands behind the call
Place = tuple[int, int]  # (bank, address); code common to all banks counts as bank 0


@dataclass
class Function:
    body: dict[int, Instruction] = field(default_factory=dict)
    calls: dict[int, Place] = field(default_factory=dict)  # address of the call -> what it calls
    notes: dict[int, str] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return sum(i.size for i in self.body.values())


class Explorer:
    def __init__(self, program: Program) -> None:
        self.program = program
        self.images = {b.number: b.code for b in program.banks}
        self.mcu = Mcu(*program.images())
        self.functions: dict[Place, Function] = {}
        self._stubs: dict[tuple[int, int], int | None] = {}
        self._waiting: list[Place] = []

    def place(self, bank: int, address: int) -> Place:
        return (0 if address < self.program.common_end else bank, address)

    def follow(self) -> dict[Place, Function]:
        for bank in self.images:
            self._found(bank, 0)
            for v in VECTORS:
                if decode(self.images[bank], v).flow in ("jump", "return"):
                    self._found(bank, v)
        while self._waiting:
            bank, address = self._waiting.pop()
            self._walk(bank, address, self.functions[bank, address])
        return self.functions

    def callers(self, wanted: Place) -> list[tuple[Place, int]]:
        """(calling function, address of the call) for each call of `wanted`."""
        return sorted((p, site) for p, f in self.functions.items() for site, called in f.calls.items() if called == wanted)

    def _found(self, bank: int, address: int) -> Place:
        place = self.place(bank, address)
        if place not in self.functions:
            self.functions[place] = Function()
            self._waiting.append(place)
        return place

    def _walk(self, bank: int, start: int, f: Function) -> None:
        here, code = self.program.bank(bank), self.images[bank]
        todo: list[tuple[int, int | None]] = [(start, None)]
        while todo:
            at, pointer = todo.pop()
            while at not in f.body:
                if at >= here.end:
                    f.notes[at] = "blank from here"
                    break
                i = decode(code, at)
                if here.closed(at, i.size):
                    f.notes[at] = "masked from here"
                    break
                if i.flow == "undefined":
                    f.notes[at] = "not an instruction"
                    break
                f.body[at] = i
                pointer = i.pointer if i.pointer is not None else pointer
                if i.flow in ("return", "computed"):
                    if i.flow == "computed":
                        todo += [(t, None) for t in self._jump_table(bank, pointer)] or self._unknown(f, at)
                    break
                if i.flow in ("jump", "call") and pointer is not None and at - 3 in f.body and f.body[at - 3].pointer is not None:
                    far = self._far_bank(bank, i.target)
                    if far is not None:
                        f.calls[at] = self._found(far, pointer)
                        if i.flow == "jump":
                            break
                        at += i.size
                        continue
                if i.flow == "jump":
                    at = i.target
                    continue
                if i.flow == "branch":
                    todo.append((i.target, pointer))
                elif i.flow == "call":
                    f.calls[at] = self._found(bank, i.target)
                    if code[i.target : i.target + 4] == POPS_RETURN_ADDRESS and not here.closed(i.target, 4):
                        ends = self._returns_to(bank, i.target, at + i.size)
                        f.notes[at] = "data behind this call" if ends else "data behind this call, end not found"
                        todo += [(t, None) for t in ends]
                        break
                at += i.size

    @staticmethod
    def _unknown(f: Function, at: int) -> list:
        f.notes[at] = "goes to a computed address"
        return []

    def _jump_table(self, bank: int, table: int | None) -> list[int]:
        """`jmp @a+dptr` into a row of equal jump instructions."""
        found, size, here = [], None, self.program.bank(bank)
        while table is not None and table < here.end and not here.closed(table, 3):
            i = decode(self.images[bank], table)
            if i.flow != "jump" or i.size != (size or i.size) or i.target >= here.end:
                break
            size = i.size
            found.append(i.target)
            table += size
        return found

    def _start(self, bank: int, address: int) -> None:
        m = self.mcu
        m.write(IRAM, 0, bytes(256))
        m.write(SFR, 0x80, bytes(128))
        m.set_sfr(SP, 0x80)
        m.bank, m.pc = bank, address

    def _far_bank(self, bank: int, stub: int) -> int | None:
        """The bank in which code goes on at DPTR after a jump to `stub`; None if `stub` is no such thing."""
        key = (bank if stub >= self.program.common_end else 0, stub)
        if key not in self._stubs:
            self._stubs[key] = None
            goal, m = 0xFFF1, self.mcu
            if not self.program.bank(bank).code[stub : stub + 1].strip(b"\xff"):
                return None
            self._start(bank, stub)
            m.set_sfr(DPH, goal >> 8)
            m.set_sfr(DPL, goal & 0xFF)
            try:
                if m.run_to([goal], budget=60) and m.sfr(SP) > 0x80 and m.bank in self.images:
                    self._stubs[key] = m.bank
            except McuError:
                pass
        return self._stubs[key]

    def _returns_to(self, bank: int, helper: int, back: int) -> list[int]:
        found, m, end = set(), self.mcu, self.program.bank(bank).end
        for value in range(256):
            self._start(bank, helper)
            m.write(IRAM, 7, bytes([value]))
            m.set_sfr(ACC, value)
            m.push(back & 0xFF)
            m.push(back >> 8)
            try:
                for _ in range(4000):  # until the return address is off the stack and the helper has jumped out of itself
                    m.run_to([], budget=1)
                    if m.sfr(SP) <= 0x80 and not helper <= m.pc < helper + 0x40:
                        if back <= m.pc < end or m.pc < back and m.pc > helper + 0x40:
                            found.add(m.pc)
                        break
            except McuError:
                pass
        return sorted(found)
