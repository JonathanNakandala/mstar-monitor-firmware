"""The packets, with a pretend monitor. Neither firmware nor the emulator is needed."""

from __future__ import annotations

import socket
import threading
from types import SimpleNamespace

import pytest
from gdb_server.framing import Channel, Closed, frame, unescape
from gdb_server.library import Refused
from gdb_server.server import DESCRIPTION, Server
from gdb_server.target import NAMES, Stop


class Pretend:
    def __init__(self) -> None:
        self.values = [n * 0x01010101 for n in range(len(NAMES))]
        self.memory = bytearray(range(256))
        self.breaks, self.watches, self.did = {}, {}, []
        self.machine = SimpleNamespace(instructions=1234, special=lambda: {0x11: 1})
        self.next = Stop()

    def registers(self):
        return list(self.values)

    def set_register(self, n, value):
        self.values[n] = value

    def read(self, address, count):
        if address + count > len(self.memory):
            raise Refused("no memory there")
        return bytes(self.memory[address : address + count])

    def write(self, address, data):
        self.memory[address : address + len(data)] = data

    def step(self):
        self.did.append("step")
        return self.next

    def run(self, interrupted):
        self.did.append("run")
        return self.next

    def __getattr__(self, name):  # add_break, remove_break, add_watch, remove_watch
        if name.startswith(("add_", "remove_")):
            return lambda *place: self.did.append((name, *place))
        raise AttributeError(name)


@pytest.fixture
def talk():
    here, there = socket.socketpair()
    here.settimeout(10)
    target = Pretend()
    server = Server(target, Channel(there.fileno(), there.fileno()))
    thread = threading.Thread(target=server.serve, daemon=True)
    thread.start()
    rest = bytearray()

    def packet() -> bytes:
        while b"#" not in rest or len(rest) < rest.index(b"#") + 3:
            got = here.recv(4096)
            assert got, "the server closed the connection"
            rest.extend(got)
        end = rest.index(b"#") + 3
        whole = bytes(rest[:end]).lstrip(b"+")
        del rest[:end]
        assert whole == frame(whole[1:-3])
        here.sendall(b"+")
        return whole[1:-3]

    def ask(data: bytes) -> bytes:
        here.sendall(frame(data))
        return packet()

    ask.target, ask.packet, ask.thread, ask.socket = target, packet, thread, here
    yield ask
    here.close()
    thread.join(10)
    there.close()
    assert not thread.is_alive()


def test_registers(talk):
    assert talk(b"g") == b"".join(b"%02x" % n * 4 for n in range(len(NAMES)))
    assert talk(b"P5=78563412") == b"OK" and talk.target.values[5] == 0x12345678
    assert talk(b"p5") == b"78563412"
    assert talk(b"p99") == b"E01" and talk(b"P99=00000000") == b"E01"
    assert talk(b"G" + b"01000000" * len(NAMES)) == b"OK" and set(talk.target.values) == {1}


def test_memory(talk):
    assert talk(b"m10,4") == b"10111213"
    assert talk(b"M10,2:aabb") == b"OK" and talk(b"X12,2:}\x03}\x04") == b"OK"
    assert talk(b"m10,4") == b"aabb2324"
    assert talk(b"mff,4") == b"E01"


def test_places_to_stop(talk):
    for packet in (b"Z0,100,3", b"z1,100,3", b"Z2,20,4", b"Z3,20,0", b"z4,20,2"):
        assert talk(packet) == b"OK"
    assert talk.target.did == [("add_break", 0x100), ("remove_break", 0x100), ("add_watch", "watch", 0x20, 4),
                               ("add_watch", "rwatch", 0x20, 1), ("remove_watch", "awatch", 0x20, 2)]
    assert talk(b"Z9,0,0") == b""


def test_running(talk):
    assert talk(b"s").startswith(b"T05") and talk(b"vCont;s:1") and talk(b"c") and talk(b"vCont;c")
    assert talk.target.did == ["step", "step", "run", "run"]
    talk.target.next = Stop(2, "", ("watch", 0x20))
    assert talk(b"c40") == b"T0201:01010101;20:40000000;watch:20;thread:1;"
    assert talk(b"?").startswith(b"T02")


def test_monitor_commands(talk):
    assert bytes.fromhex(talk(b"qRcmd," + b"count".hex().encode())[1:].decode()) == b"1234\n"
    assert talk.packet() == b"OK"


def test_what_lldb_asks(talk):
    assert talk(b"qSupported:multiprocess+").startswith(b"PacketSize=")
    first = talk(b"qXfer:features:read:target.xml:0,40")
    rest = talk(b"qXfer:features:read:target.xml:40,3fff")
    assert first[:1] == b"m" and rest[:1] == b"l" and first[1:] + rest[1:] == DESCRIPTION
    assert talk(b"QStartNoAckMode") == b"OK"
    assert talk(b"qC") == b"QC1" and talk(b"qSomethingNew") == b""


def test_a_damaged_packet_is_asked_for_again(talk):
    talk.socket.sendall(b"$g#00")
    assert talk.socket.recv(1) == b"-"
    assert talk(b"qC") == b"QC1"


@pytest.mark.parametrize("bad", [b"m", b"mxyz,4", b"G00", b"Z0", b"P1", b"M10,2:zz"])
def test_nonsense_does_not_end_the_session(talk, bad):
    assert talk(bad) == b"E01"
    assert talk(b"qC") == b"QC1"


def test_detach_ends_it(talk):
    assert talk(b"D") == b"OK"
    talk.thread.join(10)
    assert not talk.thread.is_alive()


def test_interrupt_is_noticed_while_running():
    here, there = socket.socketpair()
    with here, there:
        channel = Channel(there.fileno(), there.fileno())
        assert not channel.interrupted()
        here.sendall(b"\x03")
        assert channel.interrupted() and not channel.interrupted()
        here.close()
        with pytest.raises(Closed):
            channel.interrupted()


def test_escapes():
    assert unescape(b"a}\x03}]b") == b"a#}b"
