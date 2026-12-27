"""What a debugger does with the emulated monitor: registers, memory, breakpoints, watchpoints, step and run.

The registers are r0 to r31, the program counter and four special ones, 32 bits each. Hardware registers of the chip can not be read or
written from here: on this chip a read can change something, and the emulator has no read without that effect.
"""

from __future__ import annotations

from dataclasses import dataclass

from .library import HOOK, HOOK_STOP, READ, RUN_ON, WRITE, Machine, Refused

SPECIAL = {"sr": 0x11, "esr": 0x40, "epcr": 0x20, "eear": 0x30}
NAMES = [*(f"r{n}" for n in range(32)), "pc", *SPECIAL]
SP, PC = 1, 32
HARDWARE = range(0xA0000000, 0xA1000000)
SIGINT, SIGILL, SIGTRAP = 2, 4, 5
SLICE = 2_000_000  # instructions between two looks for an interrupt from the user
LONGEST_BLOCK = 64  # instructions the emulator runs without looking up
KINDS = {"watch": WRITE, "rwatch": READ, "awatch": READ | WRITE}  # the protocol's names
BUDGET = "instructions without"  # the emulator's words for "the slice is used up"


@dataclass
class Stop:
    signal: int = SIGTRAP
    reason: str = ""
    watch: tuple[str, int] | None = None


class Target:
    def __init__(self, machine: Machine) -> None:
        self.machine = machine
        self.breaks: dict[int, object] = {}  # address: its hook, kept alive for the library
        self.watches: dict[tuple[str, int, int], int] = {}
        self._pass: int | None = None  # do not stop at this breakpoint once: the run starts on it
        self._at_break = False

    # registers and memory

    def registers(self) -> list[int]:
        special = self.machine.special()
        return [*self.machine.registers(), *(special.get(n, 0) for n in SPECIAL.values())]

    def set_register(self, n: int, value: int) -> None:
        if n == PC:
            self.machine.do("emu_set_pc", value)
        elif n > PC:
            self.set_special(SPECIAL[NAMES[n]], value)
        else:
            values = self.machine.registers()
            values[n] = value
            self.machine.set_registers(values)

    def set_special(self, number: int, value: int) -> None:
        self.machine.do("emu_write_spr", number, value)

    @staticmethod
    def _not_hardware(address: int, count: int) -> None:
        if address < HARDWARE.stop and address + count > HARDWARE.start:
            raise Refused(f"{address:#x} is a hardware register: not read or written from the debugger")

    def read(self, address: int, count: int) -> bytes:
        self._not_hardware(address, count)
        return self.machine.read(address, count)

    def write(self, address: int, data: bytes) -> None:
        self._not_hardware(address, len(data))
        self.machine.write(address, data)

    # places to stop

    def add_break(self, address: int) -> None:
        if address in self.breaks:
            return

        def reached(_context, _registers, _pc) -> int:
            if self._pass == address:
                self._pass = None
                return RUN_ON
            self._at_break = True
            return HOOK_STOP

        hook = HOOK(reached)
        self.machine.do("emu_add_hook", address, hook, None)
        self.breaks[address] = hook

    def remove_break(self, address: int) -> None:
        if address in self.breaks:
            self.machine.do("emu_remove_hook", address)
            del self.breaks[address]

    def add_watch(self, kind: str, address: int, count: int) -> None:
        key = (kind, address, count)
        if key not in self.watches:
            self.watches[key] = self.machine.watch(address, count, KINDS[kind])

    def remove_watch(self, kind: str, address: int, count: int) -> None:
        number = self.watches.pop((kind, address, count), None)
        if number is not None:
            self.machine.do("emu_watch_remove", number)

    def _watched(self) -> Stop | None:
        hit = self.machine.watch_hit() if self.watches else None
        if hit is None:
            return None
        kind = next(k for (k, _, _), number in self.watches.items() if number == hit.id)
        return Stop(SIGTRAP, "", (kind, hit.address))

    # running

    def _start(self) -> None:
        self._pass, self._at_break = self.machine.registers()[PC], False

    def step(self) -> Stop:
        """One instruction. Where the emulator replaces a firmware routine, the step ends behind that routine."""
        self._start()
        try:
            self.machine.step_one()
        except Refused as error:
            return Stop(SIGILL, str(error))
        finally:
            self._pass = None
        return self._watched() or Stop()

    def _find_refused(self, before: bytes, start: int, first: int | None) -> Stop | None:
        """The emulator reports a refusal at the start of a block. Go back and find the instruction itself."""
        block = self.machine.instructions
        self.machine.restore(before)
        self._pass = first
        try:
            if block > start:
                self.machine.do("emu_step", block - start)
            for _ in range(LONGEST_BLOCK):
                self.machine.step_one()
        except Refused as error:
            return Stop(SIGILL, str(error))
        return None

    def run(self, interrupted=lambda: False) -> Stop:
        """Run until a breakpoint, a watched access, something the emulator refuses, or `interrupted()`."""
        self._start()
        while True:
            before, start, first = self.machine.snapshot(), self.machine.instructions, self._pass
            try:
                self.machine.do("emu_run_until", None, 0, SLICE)
            except Refused as error:
                if BUDGET not in str(error):
                    return self._find_refused(before, start, first) or Stop(SIGILL, str(error))
            if stop := self._watched():
                return stop
            if self._at_break:
                return Stop()
            self._pass = None
            if interrupted():
                return Stop(SIGINT, "interrupted")
