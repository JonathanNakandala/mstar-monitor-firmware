"""Host tests of developer mode: the receiver and interpreter built for this machine and driven through ctypes, and the
send tool against a fake monitor. Nothing is opened or sent."""

import ctypes as c
import random
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import devload_ctl as ctl  # noqa: E402

DISARMED, ARMED, RECEIVING, READY = range(4)
OK, BAD_INSN, BAD_ADDR, MISALIGNED, FUEL, BAD_CALL = range(6)
TICK, VALUE, CURVE = 1, 2, 3
MINUTE = 60_000
SHIM = """
#include "devload.h"
uint32_t dl_host_tick(void) { return 1234; }
uint32_t dl_host_peek(uint32_t i, uint32_t *v) { if (i) return 0; *v = 7; return 1; }
struct dl g[2]; /* g[1] is a guard: nothing may write it */
struct dl *t_get(void) { return &g[0]; }
uint32_t t_size(void) { return sizeof(struct dl); }
uint32_t t_guard(void) { uint32_t s = 0; for (uint32_t i = 0; i < sizeof g[1]; i++) s |= ((uint8_t *)&g[1])[i]; return s; }
uint32_t t_state(void) { return g[0].state; }
uint32_t t_last(void) { return g[0].last_run; }
"""


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    out = tmp_path_factory.mktemp("dl")
    (out / "shim.c").write_text(SHIM)
    so = out / "dl.so"
    subprocess.run(
        [
            "cc",
            "-O1",
            "-Wall",
            "-Werror",
            "-shared",
            "-fPIC",
            "-I",
            str(HERE),
            str(HERE / "vm.c"),
            str(HERE / "proto.c"),
            str(out / "shim.c"),
            "-o",
            str(so),
        ],
        check=True,
    )
    lib = c.CDLL(str(so))
    lib.t_get.restype = c.c_void_p
    lib.dl_hook_run.restype = c.c_uint32
    return lib


def frame(payload: bytes) -> bytes:
    """A message as the monitor's port buffer holds it: length, payload, checksum."""
    body = bytes([0x80 | len(payload)]) + payload
    check = 0x6E ^ 0x51
    for byte in body:
        check ^= byte
    return body + bytes([check])


class Monitor:
    def __init__(self, lib):
        self.lib, self.d, self.now = lib, c.c_void_p(lib.t_get()), 1000
        c.memset(self.d, 0, lib.t_size())  # a power cycle: the block is read from flash again

    def button(self, down, row=1, after=0):
        self.now += after
        self.lib.dl_arm_tick(self.d, row, down, self.now)

    def hold(self, ticks=3000, row=1):
        self.button(0, row)
        self.button(1, row)
        self.button(1, row, ticks)

    def send(self, payload: bytes) -> bytes:
        return self.raw(frame(payload))

    def raw(self, data: bytes) -> bytes:
        reply = (c.c_uint8 * 16)()
        n = self.lib.dl_command(self.d, data, len(data), reply, self.now)
        return bytes(reply[:n])

    def load(self, image: bytes, hook=VALUE):
        return [self.send(m) for m in ctl.upload(image, hook)]

    def run(self, a0=0, a1=0, hook=VALUE, otherwise=99):
        return self.lib.dl_hook_run(self.d, hook, a0, a1, otherwise)


def armed(lib) -> Monitor:
    m = Monitor(lib)
    m.hold()
    assert lib.t_state() == ARMED
    return m


def words(*values: int) -> bytes:
    return b"".join(struct.pack("<I", v & 0xFFFFFFFF) for v in values)


RET = 0x00008067


def test_disarmed_is_invisible_and_no_message_arms(lib):
    m = Monitor(lib)
    rng = random.Random(1)
    assert all(m.send(p) == b"" for p in ctl.upload(words(RET), VALUE))
    for command in range(256):
        args = bytes(rng.randrange(256) for _ in range(rng.randrange(9)))
        assert m.send(ctl.payload(command, args)) == b""
    assert lib.t_state() == DISARMED
    assert m.run() == 99


def test_arming_needs_the_row_a_new_press_and_three_seconds(lib):
    m = Monitor(lib)
    m.hold(ticks=2999)
    m.hold(row=0)
    assert lib.t_state() == DISARMED
    m = Monitor(lib)  # already down when the row gets the focus: that press does not count
    m.button(0, row=0)
    m.button(1)
    m.button(1, after=10_000)
    assert lib.t_state() == DISARMED
    m.hold()
    assert lib.t_state() == ARMED
    m.button(1, after=10_000)  # still held: no second change
    assert lib.t_state() == ARMED
    m.hold()
    assert lib.t_state() == DISARMED


def test_disarms_when_idle_after_eight_hours_and_at_a_restart(lib):
    m = armed(lib)
    m.lib.dl_idle_tick(m.d, m.now + 30 * MINUTE - 1)
    assert lib.t_state() == ARMED
    m.lib.dl_idle_tick(m.d, m.now + 30 * MINUTE)
    assert lib.t_state() == DISARMED
    m = armed(lib)
    for _ in range(19):  # kept busy every 25 minutes
        m.now += 25 * MINUTE
        assert m.send(ctl.payload(ctl.STATUS))
        m.lib.dl_idle_tick(m.d, m.now)
    assert lib.t_state() == ARMED
    m.lib.dl_idle_tick(m.d, m.now + 6 * MINUTE)
    assert lib.t_state() == DISARMED
    armed(lib)
    assert Monitor(lib).lib.t_state() == DISARMED


def test_damaged_and_out_of_order_uploads(lib):
    m = armed(lib)
    image = words(*([0x13] * 20), RET)
    messages = ctl.upload(image, VALUE)
    m.send(messages[0])
    bad = bytearray(frame(messages[1]))
    bad[6] ^= 1
    assert m.raw(bytes(bad))[1] == 2  # message checksum
    assert m.send(messages[2])[1] == 5  # out of order
    assert m.send(messages[1])[1] == 0
    assert m.send(messages[1])[1] == 0  # repeated after a lost reply
    assert m.send(messages[-1])[1] == 1  # commit before the end
    for message in messages[2:-1]:
        assert m.send(message)[1] == 0
    assert m.send(messages[-1])[2] == READY
    begin = struct.pack(">HIBB", len(image), zlib.crc32(image) ^ 1, 1, VALUE)
    m.send(ctl.payload(ctl.BEGIN, begin))
    for message in messages[1:-1]:
        m.send(message)
    assert m.send(messages[-1])[1:4] == bytes([6, ARMED, 0])  # CRC: nothing is kept
    assert m.run() == 99


@pytest.mark.parametrize(
    ("length", "abi", "hook", "error"),
    [(2052, 1, 2, 3), (0, 1, 2, 3), (6, 1, 2, 3), (8, 2, 2, 4), (8, 1, 0, 4), (8, 1, 4, 4)],
)
def test_begin_limits(lib, length, abi, hook, error):
    m = armed(lib)
    assert m.send(ctl.payload(ctl.BEGIN, struct.pack(">HIBB", length, 0, abi, hook)))[1] == error
    assert lib.t_state() == ARMED


@pytest.mark.parametrize(
    ("image", "status"),
    [
        (words(0x0000006F), FUEL),  # j .
        (words(0x20000537, 0x00052023, RET), BAD_ADDR),  # store to 0x20000000
        (words(0xA0000537, 0x00052023, RET), BAD_ADDR),  # store to a register address
        (words(0x20000537, 0x00050067), BAD_ADDR),  # call out of the program
        (words(0x00002023, RET), BAD_ADDR),  # store into its own code (address 0)
        (words(0x00012023, RET), BAD_ADDR),  # store at the top of the stack, one past the end
        (words(0x00202503, RET), MISALIGNED),
        (words(0x00100893, 0x00000013, 0x06300893, 0x00000073, RET), BAD_CALL),
        (words(0x00100073), BAD_INSN),  # ebreak
        (words(0xFFFFFFFF), BAD_INSN),
        (words(0x00000013), BAD_ADDR),  # runs off the end
    ],
)
def test_faults_are_contained_and_remove_the_function(lib, image, status):
    m = armed(lib)
    m.load(image)
    assert m.run() == 99
    assert (lib.t_last(), lib.t_state(), lib.t_guard()) == (status, ARMED, 0)


@pytest.mark.parametrize(("hook", "fits"), [(TICK, False), (CURVE, False), (VALUE, True)])
def test_each_hook_has_its_budget(lib, hook, fits):
    m = armed(lib)
    # li t0, 1500; addi t0, t0, -1; bnez t0, -4; ret: about 3000 instructions
    m.load(words(0x5DC00293, 0xFFF28293, 0xFE029EE3, RET), hook)
    m.run(hook=hook)
    assert lib.t_last() == (OK if fits else FUEL)


def test_third_fault_disarms(lib):
    m = armed(lib)
    for _ in range(3):
        m.load(words(0x0000006F))
        m.run()
    assert lib.t_state() == DISARMED


def test_random_code_never_escapes(lib):
    m = armed(lib)
    rng = random.Random(2718)
    opcodes = (0x37, 0x17, 0x6F, 0x67, 0x63, 0x03, 0x23, 0x13, 0x33, 0x73)
    for _ in range(3000):
        image = words(
            *(
                (rng.getrandbits(32) & ~0x7F) | rng.choice(opcodes)
                for _ in range(rng.randrange(1, 64))
            )
        )
        if lib.t_state() == DISARMED:
            m.hold()
        m.load(image)
        m.run(rng.getrandbits(32), rng.getrandbits(32))
        assert lib.t_guard() == 0


def compiled(source: str, out: Path) -> bytes:
    try:
        return ctl.build(HERE / "examples" / source, out)
    except ctl.Stop as error:
        pytest.skip(str(error))


def test_the_curve_example_only_lowers(lib, tmp_path):
    m = armed(lib)
    m.load(compiled("soft_highlights.c", tmp_path), CURVE)
    full = 0xFFF00000
    gains = [m.run(i, full // 1000 * i, CURVE, 1000) for i in (0, 5, 10, 20, 30, 900)]
    assert gains == [1000, 1000, 1000, 875, 750, 750] and lib.t_last() == OK


class Fake:
    """A transport in front of the real receiver; `stock` answers everything with the null message."""

    def __init__(self, monitor, stock=False, lose=()):
        self.monitor, self.stock, self.lose, self.sent, self.closed = (
            monitor,
            stock,
            set(lose),
            [],
            False,
        )

    def exchange(self, message):
        self.sent.append(message)
        data = b"" if self.stock else self.monitor.send(message)
        if len(self.sent) - 1 in self.lose:
            raise TimeoutError("reply lost")
        raw = bytes([0x6E, 0x80 | len(data)]) + data
        check = 0x50
        for byte in raw:
            check ^= byte
        return raw + bytes([check]) + bytes(4)

    def close(self):
        self.closed = True


def run_tool(tmp_path, fake, *args):
    compiled("signal_values.c", tmp_path)  # skips without a compiler
    return ctl.main([*args, "--execute"], transport_factory=lambda: fake)


def test_without_execute_nothing_is_opened(tmp_path, capsys):
    compiled("signal_values.c", tmp_path)

    def opened():
        raise AssertionError("opened")

    source = str(HERE / "examples/signal_values.c")
    for args in (
        ["send", source, "--hook", "value"],
        ["status"],
        ["log"],
        ["stop"],
        ["build", source],
    ):
        assert ctl.main(args, transport_factory=opened) == 0
    assert "DRY RUN" in capsys.readouterr().out


@pytest.mark.parametrize("lose", [(), (1,), (3,), (7,)])
def test_the_tool_uploads_even_with_a_lost_reply(lib, tmp_path, lose, capsys):
    m = armed(lib)
    fake = Fake(m, lose=lose)
    source = str(HERE / "examples/signal_values.c")
    assert run_tool(tmp_path, fake, "send", source, "--hook", "value") == 0, capsys.readouterr().out
    assert lib.t_state() == READY and fake.closed


@pytest.mark.parametrize("stock", [True, False])
def test_the_tool_sends_no_program_to_a_monitor_that_does_not_answer(lib, tmp_path, stock):
    fake = Fake(Monitor(lib), stock=stock)  # stock firmware, or a disarmed developer build
    source = str(HERE / "examples/signal_values.c")
    assert run_tool(tmp_path, fake, "send", source, "--hook", "value") == 1
    assert fake.sent == [ctl.payload(ctl.STATUS)]


def test_every_example_fits(tmp_path):
    for source in (HERE / "examples").glob("*.c"):
        assert 0 < len(compiled(source.name, tmp_path)) <= ctl.CODE_MAX


@pytest.mark.parametrize("name", ["signal_values", "soft_highlights"])
def test_the_programs_of_the_emulator_tests_are_the_examples(tmp_path, name):
    """Another compiler version may give other, equally good bytes: then make the .rv32.txt files again."""
    kept = (HERE / f"examples/{name}.rv32.txt").read_text().strip()
    assert compiled(f"{name}.c", tmp_path).hex() == kept
