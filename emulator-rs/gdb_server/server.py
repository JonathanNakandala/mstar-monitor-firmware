"""Answers the packets of a debugger. What it does not know gets the empty answer, which means "not supported"."""

from __future__ import annotations

import struct
import sys

from . import framing
from .library import Refused
from .target import NAMES, PC, SP, Stop, Target

WATCHES = {2: "watch", 3: "rwatch", 4: "awatch"}
HELP = ["monitor count          instructions executed so far", "monitor special        the special registers",
        "monitor special N=V    set one (hexadecimal)", "monitor places         breakpoints and watchpoints"]


def _description() -> bytes:
    """The registers, for debuggers that ask. The processor is not named: gdb and lldb do not know it."""
    kinds = {"pc": ' type="code_ptr" generic="pc"', "r1": ' type="data_ptr" generic="sp"', "r9": ' generic="ra"'}
    rows = "".join(f'<reg name="{name}" bitsize="32" regnum="{n}"{kinds.get(name, "")}/>' for n, name in enumerate(NAMES))
    return ('<?xml version="1.0"?><!DOCTYPE target SYSTEM "gdb-target.dtd"><target version="1.0">'
            f'<feature name="aeon.registers">{rows}</feature></target>').encode()


DESCRIPTION = _description()
# lldb shows registers only for a processor it knows. It does not know this one, so it is told the name of another 32-bit little-endian
# processor. Of those, lldb has no disassembler for this one: it shows no instructions, instead of wrong ones.
HOST = b"triple:" + b"hexagon-unknown-unknown".hex().encode() + b";endian:little;ptrsize:4;"
FIXED = {b"qHostInfo": HOST, b"qAttached": b"1", b"qC": b"QC1", b"qfThreadInfo": b"m1", b"qsThreadInfo": b"l", b"vCont?": b"vCont;c;C;s;S",
         b"qSupported": b"PacketSize=4000;qXfer:features:read+;QStartNoAckMode+", b"H": b"OK", b"T": b"OK"}


def _word(value: int) -> bytes:
    return struct.pack("<I", value & 0xFFFFFFFF).hex().encode()


def _value(text: bytes) -> int:
    return struct.unpack("<I", bytes.fromhex(text.decode()))[0]


class Server:
    def __init__(self, target: Target, channel: framing.Channel, trace: bool = False) -> None:
        self.target, self.channel, self.trace = target, channel, trace
        self.last = Stop()
        self.open = True

    def _say(self, text: str) -> None:
        self.channel.send(b"O" + (text + "\n").encode().hex().encode())

    def _stopped(self) -> bytes:
        registers = self.target.registers()
        out = b"T%02x" % self.last.signal + b"".join(b"%02x:%b;" % (n, _word(registers[n])) for n in (SP, PC))
        if self.last.watch:
            out += b"%b:%x;" % (self.last.watch[0].encode(), self.last.watch[1])
        return out + b"thread:1;"

    def _go(self, step: bool) -> bytes:
        self.last = self.target.step() if step else self.target.run(self.channel.interrupted)
        if self.last.reason:
            print(f"stopped: {self.last.reason}", file=sys.stderr, flush=True)
        return self._stopped()

    def answer(self, packet: bytes) -> bytes | None:
        """The reply, or None when there is none to give."""
        for start, reply in FIXED.items():
            if packet == start or (start in (b"qSupported", b"H", b"T") and packet.startswith(start)):
                return reply
        if packet.startswith(b"qXfer:features:read:target.xml:"):
            offset, count = (int(n, 16) for n in packet.rsplit(b":", 1)[1].split(b","))
            part = DESCRIPTION[offset : offset + count]
            return (b"m" if offset + count < len(DESCRIPTION) else b"l") + part
        if packet == b"QStartNoAckMode":
            self.channel.send(b"OK")
            self.channel.acknowledge = False
            return None
        if packet.startswith(b"qRcmd,"):
            return self._monitor(bytes.fromhex(packet[6:].decode()).decode(errors="replace"))
        if packet.startswith(b"vCont;"):
            return self._go(packet[6:7] in b"sS")
        act = getattr(self, f"_do_{packet[:1].decode(errors='replace')}", None) if packet[:1] != b"?" else None
        if packet == b"?":
            return self._stopped()
        return act(packet[1:]) if act else b""

    # one method for each letter of the protocol

    def _do_g(self, _: bytes) -> bytes:
        return b"".join(map(_word, self.target.registers()))

    def _do_G(self, body: bytes) -> bytes:
        values = struct.unpack(f"<{len(NAMES)}I", bytes.fromhex(body.decode()))
        for n, (value, before) in enumerate(zip(values, self.target.registers(), strict=True)):
            if value != before:
                self.target.set_register(n, value)
        return b"OK"

    def _do_p(self, body: bytes) -> bytes:
        return _word(self.target.registers()[int(body.split(b";")[0], 16)])

    def _do_P(self, body: bytes) -> bytes:
        n, value = body.split(b";")[0].split(b"=")
        self.target.set_register(range(len(NAMES))[int(n, 16)], _value(value))
        return b"OK"

    def _do_m(self, body: bytes) -> bytes:
        address, count = (int(n, 16) for n in body.split(b","))
        return self.target.read(address, count).hex().encode()

    def _do_M(self, body: bytes) -> bytes:
        place, data = body.split(b":")
        self.target.write(int(place.split(b",")[0], 16), bytes.fromhex(data.decode()))
        return b"OK"

    def _do_X(self, body: bytes) -> bytes:
        place, data = body.split(b":", 1)
        self.target.write(int(place.split(b",")[0], 16), framing.unescape(data))
        return b"OK"

    def _do_c(self, body: bytes, step: bool = False) -> bytes:
        if body:
            self.target.set_register(PC, int(body, 16))
        return self._go(step)

    def _do_s(self, body: bytes) -> bytes:
        return self._do_c(body, True)

    def _do_C(self, body: bytes, step: bool = False) -> bytes:  # "continue with this signal": there are no signals here
        return self._do_c(body.partition(b";")[2], step)

    def _do_S(self, body: bytes) -> bytes:
        return self._do_C(body, True)

    def _places(self, body: bytes, add: bool) -> bytes:
        kind, address, count = (int(n, 16) for n in body.split(b";")[0].split(b","))
        if kind in (0, 1):
            (self.target.add_break if add else self.target.remove_break)(address)
        elif kind in WATCHES:
            (self.target.add_watch if add else self.target.remove_watch)(WATCHES[kind], address, max(count, 1))
        else:
            return b""
        return b"OK"

    def _do_Z(self, body: bytes) -> bytes:
        return self._places(body, True)

    def _do_z(self, body: bytes) -> bytes:
        return self._places(body, False)

    def _do_D(self, _: bytes) -> bytes:
        self.open = False
        return b"OK"

    def _do_k(self, _: bytes) -> None:
        self.open = False

    def _monitor(self, line: str) -> bytes:
        words = line.split(maxsplit=1)
        match words:
            case ["count"]:
                out = [str(self.target.machine.instructions)]
            case ["special"]:
                out = [f"{n:#06x} = {v:#010x}" for n, v in sorted(self.target.machine.special().items())]
            case ["special", change] if "=" in change:
                n, v = (int(x, 16) for x in change.split("="))
                self.target.set_special(n, v)
                out = [f"{n:#06x} = {self.target.machine.special().get(n, 0):#010x}"]
            case ["places"]:
                out = [f"break {a:#x}" for a in self.target.breaks] + [f"{k} {a:#x} {n}" for k, a, n in self.target.watches]
            case _:
                out = HELP
        for text in out:
            self._say(text)
        return b"OK"

    def serve(self) -> None:
        """Until the debugger detaches or goes away."""
        while self.open:
            try:
                packet = self.channel.receive()
                if self.trace:
                    print(f"-> {packet[:100]!r}", file=sys.stderr)
                try:
                    reply = self.answer(packet)
                except (Refused, ValueError, IndexError, struct.error) as error:
                    print(f"refused {packet[:40]!r}: {error}", file=sys.stderr, flush=True)
                    reply = b"E01"
                if reply is not None:
                    self.channel.send(reply)
            except framing.Closed:
                return
