"""Faults of the link and the monitor while its power stays on, injected into the fake chip.

A fault is (kind, step, seed). `step` counts transport calls (writes and reads) from 1, except for the
flash kinds, where it counts erase and program operations. The same three give the same run.

`FaultyBridge` sits where the ISP channel is; `FakeHid` sits below `fwtool.isp.HidTransport`, so that
its report framing is exercised as well. What the real hub and chip do in these cases is not measured.
"""

import random
from typing import NamedTuple

from fwtool import layout
from fwtool.fake import FakeBridge, Faults
from fwtool.isp import END

# What can happen to a transport write, to a transport read, and to an erase or program.
WRITE_KINDS = ("refused", "truncated", "drop_byte", "repeat_byte")
READ_KINDS = ("corrupt_reply", "short_reply", "long_reply", "lost_reply", "late_reply")
ANY_KINDS = ("disconnect", "leave_isp", "leave_isp_reads_00", "leave_isp_reads_ff", "busy_forever",
             "busy_a_while", "busy_past_limit")
FLASH_KINDS = ("program_bad_once", "program_bad_always", "erase_stuck_once", "erase_stuck_always")
# Status polls answered busy. IspFlash gives up after 1500.
BUSY_POLLS = {"busy_forever": -1, "busy_a_while": 20, "busy_past_limit": 1600}
SECOND_CORE, HALT_STATUS = 0x100FD7, 0x42A


class Fault(NamedTuple):
    kind: str
    step: int
    seed: int = 0

    def rng(self) -> random.Random:
        return random.Random(f"{self.seed}/{self.kind}/{self.step}")


def mangle(data: bytes, kind: str, rng: random.Random) -> bytes:
    """`data` with one byte lost, repeated or (replies) changed, or cut short or too long."""
    if not data:
        return data
    at = rng.randrange(len(data))
    if kind in ("drop_byte", "short_reply"):
        return data[:at] + data[at + 1 :]
    if kind in ("repeat_byte", "long_reply"):
        return data[: at + 1] + data[at:]
    return data[:at] + bytes([data[at] ^ (1 << rng.randrange(8))]) + data[at + 1 :]


class FaultyBridge(FakeBridge):
    """A FakeBridge that suffers one fault. `unhalted` lists erases and programs done with a processor
    running; `fired` says whether the step was reached."""

    def __init__(self, image: bytes, fault: Fault | None = None) -> None:
        super().__init__(image)
        self.fault = fault
        self.rng = fault.rng() if fault else random.Random(0)
        self.step = 0
        self.fired = False
        self.gone = False
        self.busy = 0  # status polls still to be answered busy; -1 for ever
        self.filler: int | None = None  # outside ISP, every reply is this byte
        self.stale: bytes | None = None  # a late reply, waiting to answer the next request
        self.bad_page: int | None = None
        self.stuck: int | None = None
        self.unhalted: list[int] = []
        self.trace: list[tuple[str, int, bytes]] | None = None

    def heal(self) -> None:
        """The link works again. The monitor was never unpowered: the chip keeps its write-enable
        latch and the bridge its half-sent command."""
        self.fault, self.gone, self.busy, self.filler, self.stale = None, False, 0, None, None
        self.bad_page = self.stuck = None
        self.faults = Faults()

    def _due(self) -> str | None:
        self.step += 1
        f = self.fault
        if f is None or f.kind in FLASH_KINDS or self.step != f.step:
            return None
        self.fired = True
        return f.kind

    def _monitor_event(self, kind: str) -> None:
        if kind == "disconnect":
            self.gone = True
        elif kind.startswith("leave_isp"):
            # The monitor restarts its own firmware: ISP ends and both processors run.
            self.in_isp, self.wel, self.pending, self.reply = False, False, b"", b""
            self.registers.clear()
            self.filler = {"leave_isp_reads_00": 0x00, "leave_isp_reads_ff": 0xFF}.get(kind)
        elif kind in BUSY_POLLS:
            self.busy = BUSY_POLLS[kind]

    def write(self, channel: int, data: bytes) -> None:
        kind = self._due()
        if self.trace is not None:
            self.trace.append(("w", channel, bytes(data)))
        if kind in ANY_KINDS:
            self._monitor_event(kind)
        if self.gone:
            if kind == "disconnect" and self.rng.random() < 0.5:  # half of them: part of it got out
                super().write(channel, data[: self.rng.randrange(len(data))] or data)
            raise OSError("USB write failed: device disconnected")
        if kind in ("refused", "truncated"):
            sent = data[: self.rng.randrange(len(data))] if kind == "truncated" else b""
            if sent:
                super().write(channel, sent)
            raise OSError("USB write failed: the bridge reports a refused byte")
        if kind in ("drop_byte", "repeat_byte"):
            data = mangle(data, kind, self.rng)
        if not data:
            return
        if self.filler is not None and data == b"MSTAR":
            self.filler = None
        super().write(channel, data)

    def read(self, channel: int, length: int) -> bytes:
        kind = self._due()
        if self.trace is not None:
            self.trace.append(("r", channel, length.to_bytes(4, "big")))
        if kind in ANY_KINDS:
            self._monitor_event(kind)
        if self.gone:
            raise OSError("USB read failed: device disconnected")
        if self.filler is not None:
            self.reply = b""
            return bytes([self.filler]) * length
        out = super().read(channel, length)
        if self.stale is not None:
            out, self.stale = self.stale[:length], None
        if kind == "lost_reply":
            raise TimeoutError("no reply")
        if kind == "late_reply":
            self.stale = out
            raise TimeoutError("no reply")
        if kind in ("corrupt_reply", "short_reply", "long_reply"):
            out = mangle(out, kind, self.rng)
        return out

    def _isp(self, data: bytes) -> None:
        # A lone END whose byte was lost or repeated is no END: the fake ignores it, as for any
        # frame it does not know, and the transaction stays open.
        if data[:1] == bytes([END]) and len(data) > 1:
            return
        super()._isp(data)

    def _answer(self, command: bytes) -> bytes:
        if self.busy:
            if command[:1] == b"\x05":
                self.busy -= self.busy > 0
                return bytes([0x01 | (0x02 if self.wel else 0)])
            return b"\xff" * 0x10000  # a busy chip drives nothing
        return super()._answer(command)

    def _execute(self, command: bytes) -> None:
        if not self.busy:  # a busy chip ignores every command but the status read
            super()._execute(command)

    def _operate(self, kind: str, address: int, run) -> None:
        if not (self.registers.get(SECOND_CORE, 0) & 0x80 and self.registers.get(HALT_STATUS, 0) & 1):
            self.unhalted.append(address)
        f = self.fault
        if f is not None and f.kind in FLASH_KINDS and f.step == self.operations + 1:
            self.fired = True
            if f.kind.startswith("program") and kind == "program":
                self.bad_page = address - address % layout.PAGE
                self.faults.corrupt_program[address] = 1 if f.kind.endswith("once") else 1_000_000
            elif f.kind.startswith("erase") and kind == "erase":
                self.stuck = layout.sector_of(address)
                self.faults.stuck_erase.add(self.stuck)
        super()._operate(kind, address, run)
        if self.stuck is not None and f is not None and f.kind == "erase_stuck_once":
            self.faults.stuck_erase.discard(self.stuck)


HID_OUT_KINDS = ("out_refused", "out_lost", "out_repeated", "hid_disconnect")
HID_IN_KINDS = ("in_lost", "in_repeated", "in_late", "in_corrupt", "in_short", "hid_disconnect")


class FakeHid:
    """The hub's HID reports over a FakeBridge. `step` counts reports, out and in."""

    def __init__(self, bridge: FakeBridge, fault: Fault | None = None) -> None:
        self.bridge, self.fault = bridge, fault
        self.rng = fault.rng() if fault else random.Random(0)
        self.step, self.fired, self.gone = 0, False, False
        self.queue: list[bytes] = []
        self.late: list[bytes] = []
        self.part = bytearray()

    def heal(self) -> None:
        self.fault, self.gone, self.queue, self.late = None, False, [], []

    def _due(self, kinds: tuple[str, ...]) -> str | None:
        self.step += 1
        f = self.fault
        if f is None or f.step != self.step or f.kind not in kinds:
            return None
        self.fired = True
        self.gone = f.kind == "hid_disconnect"
        return f.kind

    def write(self, raw: bytes) -> None:
        report = raw[1:]
        kind = self._due(HID_OUT_KINDS)
        if self.gone or kind == "out_refused":
            raise OSError("hid write error")
        if kind == "out_lost":
            return
        for _ in range(2 if kind == "out_repeated" else 1):
            self._accept(report)

    def _accept(self, report: bytes) -> None:
        command, channel = report[0], report[1]
        if command == 0x92:
            self.part += report[4 : 4 + report[2]]
            if not report[3]:
                data, self.part = bytes(self.part), bytearray()
                if data:
                    self.bridge.write(channel, data)
        elif command == 0x93:
            out = self.bridge.read(channel, int.from_bytes(report[2:6], "little"))
            self.queue += [bytes([0x94, channel, len(out[i : i + 60]), 0]) + out[i : i + 60]
                           for i in range(0, len(out), 60)]
            self.queue += self.late  # arrives after the request that drained for it
            self.late = []

    def read(self, _size: int, timeout: int = 0) -> bytes:
        if self.gone:
            raise OSError("hid read error")
        if not self.queue:
            return b""
        report = self.queue.pop(0)
        kind = self._due(HID_IN_KINDS)
        if kind == "hid_disconnect":
            raise OSError("hid read error")
        if kind == "in_lost":
            return b""
        if kind == "in_late":  # this report and the rest of the reply miss their request
            self.late, self.queue = [report, *self.queue], []
            return b""
        if kind == "in_repeated":
            self.queue.insert(0, report)
        elif kind in ("in_corrupt", "in_short"):
            body = mangle(report[4:], "corrupt_reply" if kind == "in_corrupt" else "short_reply", self.rng)
            report = bytes([report[0], report[1], len(body), 0]) + body
        return report
