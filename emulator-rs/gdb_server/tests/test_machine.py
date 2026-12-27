"""The debugger on a small made-up program in the emulator. It needs the emulator's library, but no firmware."""

from __future__ import annotations

import pytest
from gdb_server import library
from gdb_server.target import PC, SIGILL, SIGINT, SIGTRAP, Target

CODE, DATA = 0x2000000, 0x2010000
LOOP = CODE + 8  # movhi, addi, then: add 1 to r5, store it, load it, jump back


def add(d: int, a: int, number: int) -> int:
    return 0b111111 << 26 | d << 21 | a << 16 | number & 0xFFFF


def high(d: int, number: int) -> int:
    return 0b110000 << 26 | d << 21 | number << 5 | 1


def store(b: int, a: int, offset: int) -> int:
    return 0b111011 << 26 | b << 21 | a << 16 | offset


def load(d: int, a: int, offset: int) -> int:
    return store(d, a, offset) | 2


def jump(by: int) -> int:
    return 0b111001 << 26 | (by & 0x1FFFFFF) << 1 | 1


@pytest.fixture
def target():
    if library.path() is None:
        pytest.skip("needs the emulator library: cargo build --release --locked -p emu-ffi, in emulator-rs/")
    machine = library.Machine(b"\xff" * 0x1000000, "dell-up2718q")
    program = [high(6, DATA >> 16), add(5, 0, 0), add(5, 5, 1), store(5, 6, 0), load(7, 6, 0), jump(-12)]
    machine.write(CODE, b"".join(word.to_bytes(4, "big") for word in program))
    t = Target(machine)
    t.set_register(PC, CODE)
    yield t
    machine.close()


def value(t: Target, n: int) -> int:
    return t.registers()[n]


def test_steps(target):
    places = []
    for _ in range(6):
        assert target.step().signal == SIGTRAP
        places.append(value(target, PC) - CODE)
    assert places == [4, 8, 12, 16, 20, 8]
    assert (value(target, 5), value(target, 6), value(target, 7)) == (1, DATA, 1)


def test_breakpoint_stops_before_the_instruction_every_time(target):
    target.write(DATA, bytes(4))
    target.add_break(LOOP + 4)
    seen = []
    for _ in range(3):
        stop = target.run()
        assert (stop.signal, stop.watch, value(target, PC)) == (SIGTRAP, None, LOOP + 4)
        seen.append((value(target, 5), int.from_bytes(target.read(DATA, 4), "little")))
    assert seen == [(1, 0), (2, 1), (3, 2)]
    target.step()
    assert value(target, PC) == LOOP + 8, "a step leaves the breakpoint"
    target.remove_break(LOOP + 4)
    assert target.run(lambda: True).signal == SIGINT


@pytest.mark.parametrize("kind, after", [("watch", 8), ("rwatch", 12), ("awatch", 8)])
def test_watchpoint_stops_right_after_the_access(target, kind, after):
    target.add_watch(kind, DATA, 4)
    stop = target.run()
    assert stop.watch == (kind, DATA) and value(target, PC) == LOOP + after
    target.remove_watch(kind, DATA, 4)
    assert target.run(lambda: True).signal == SIGINT


def test_a_refused_access_is_found_to_the_instruction(target):
    target.machine.write(CODE + 16, load(7, 0, 0).to_bytes(4, "big"))
    target.machine.write(CODE + 12, high(0, 0x9000).to_bytes(4, "big"))  # r0 now points to where there is no memory
    stop = target.run()
    assert stop.signal == SIGILL and stop.reason
    assert value(target, PC) == CODE + 16


def test_hardware_registers_are_left_alone(target):
    for do in (lambda: target.read(0xA0001000, 4), lambda: target.write(0xA0FFFFFF, b"12"), lambda: target.read(0x9FFFFFFF, 2)):
        with pytest.raises(library.Refused, match="hardware register"):
            do()


def test_registers_can_be_set(target):
    target.set_register(9, 0xDEADBEEF)
    target.set_register(34, 0x1234)  # esr
    assert (value(target, 9), value(target, 34)) == (0xDEADBEEF, 0x1234)
