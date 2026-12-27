"""The "short" USB read wait of fwtool's HidTransport against the "fixed" one (isp.HidTransport.READ_WAITS).

Fake only: a `hid.Device` look-alike over fwtool's fake chip, on a virtual clock. A report sent takes
1.8 ms; a reply is queued one report time after its request. Faults are keyed by the number of the
one-byte read (the status polls), which is the same in both modes because the frames are the same.

What is shown: the two modes send the same frames, in the same order, and end the same way under a
late reply, a reply that never comes, a report with no data, and a stale report already queued; a
stale report is never returned as a status; and in the one case where the modes differ (an unasked
report that arrives 12 to 20 ms after a clean read) "short" stops with an error where "fixed" drops it.
"""

import pytest

from fwtool import usb_bridge
from fwtool import layout
from fwtool.fake import FakeBridge
from fwtool.flasher import Config, Flasher
from fwtool.guard import Guard
from fwtool.isp import ISP_CHANNEL, HidTransport, IspFlash

REPORT_S = 0.0018
SCRATCH = 0xFF0000


class Clock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t


class Device:
    """`faults`: {number of the one-byte read: fault}, one of
    ("late", s)            the reply comes s seconds after the request
    ("never",)             no reply
    ("empty",)             a reply report that carries no byte, then nothing
    ("queued", byte)       an unasked report is already there when the read begins
    ("stale_first", byte)  an unasked report comes after the request, just before the reply
    ("after", s, byte)     an unasked report comes s seconds after the reply
    """

    def __init__(self, bridge, clock, faults=None):
        self.bridge, self.clock, self.faults = bridge, clock, dict(faults or {})
        self.frames: list[bytes] = []
        self.pending: list[tuple[float, int, bytes]] = []
        self.payload = bytearray()
        self.polls = self.seq = 0
        self.read_starts: list[float] = []  # when each one-byte request was sent

    def _put(self, when: float, data: bytes) -> None:
        self.seq += 1
        self.pending.append((when, self.seq, (bytes([0x94, ISP_CHANNEL, len(data), 0]) + data).ljust(64, b"\0")))
        self.pending.sort()

    def write(self, data: bytes) -> int:
        self.clock.t += REPORT_S
        self.frames.append(bytes(data))
        kind, channel = data[1], data[2]
        if kind == 0x92:
            self.payload += data[5 : 5 + data[3]]
            if not data[4]:
                payload, self.payload = bytes(self.payload), bytearray()
                self.bridge.write(channel, payload)
                if payload == b"\x11" and self.faults.get(self.polls + 1, ("",))[0] == "queued":
                    self._put(self.clock.t, bytes([self.faults[self.polls + 1][1]]))
        elif kind == 0x93:
            length = int.from_bytes(data[3:7], "little")
            got, now = self.bridge.read(channel, length), self.clock.t
            fault = ("",)
            if length == 1:
                self.polls += 1
                self.read_starts.append(now)
                fault = self.faults.get(self.polls, fault)
            if fault[0] == "never":
                return len(data)
            if fault[0] == "empty":
                self._put(now + REPORT_S, b"")
                return len(data)
            if fault[0] == "stale_first":
                self._put(now + REPORT_S / 2, bytes([fault[1]]))
            delay = fault[1] if fault[0] == "late" else REPORT_S
            for at in range(0, len(got), 60):
                self._put(now + delay + at / 60 * 1e-4, got[at : at + 60])
            if fault[0] == "after":
                self._put(now + REPORT_S + fault[1], bytes([fault[2]]))
        return len(data)

    def read(self, size: int, timeout: int | None = None) -> bytes:
        wait = (timeout or 0) / 1000.0
        if self.pending and self.pending[0][0] <= self.clock.t + wait:
            when, _, report = self.pending.pop(0)
            self.clock.t = max(self.clock.t, when)
            return report
        self.clock.t += wait
        return b""


@pytest.fixture
def clock(monkeypatch):
    clk = Clock()
    monkeypatch.setattr(usb_bridge, "time", clk)
    return clk


def session(clock, mode, faults=None, image=None):
    device = Device(FakeBridge(image or bytes(layout.FLASH_SIZE)), clock, faults)
    transport = HidTransport(device, read_wait=mode)
    flash = IspFlash(transport, sleep=lambda _s: None, halt_cores=False)
    flash.prepare_write()
    return device, transport, flash


def write_sector(clock, mode, faults=None, nonff=3):
    """One byte-mode sector through the real flasher and guard. (outcome, frames, chip, retries, transport)."""
    chip = bytes(layout.FLASH_SIZE)
    wanted = bytearray(chip)
    wanted[SCRATCH : SCRATCH + layout.SECTOR] = bytes(nonff) + b"\xff" * (layout.SECTOR - nonff)
    device, transport, flash = session(clock, mode, faults, chip)
    flasher = Flasher(flash, Config(link_frames=0))
    flasher.guard = Guard(flasher._read, chip, (), flasher._alive)
    notes = []
    flasher._note = lambda kind, sector, detail: notes.append((kind, sector, detail))
    try:
        flasher._write_sector(SCRATCH, bytes(wanted), None)
        outcome = "done"
    except Exception as e:
        outcome = f"{type(e).__name__}: {e}"
    return outcome, device.frames, bytes(device.bridge.memory[SCRATCH : SCRATCH + layout.SECTOR]), notes, transport


# -- the wait itself ----------------------------------------------------------------------------


def test_the_default_is_short_and_the_environment_or_the_argument_selects_fixed(clock, monkeypatch):
    monkeypatch.delenv(HidTransport.READ_WAIT_ENV, raising=False)
    assert HidTransport(Device(None, clock)).read_wait == "short"
    monkeypatch.setenv(HidTransport.READ_WAIT_ENV, "fixed")
    assert HidTransport(Device(None, clock)).read_wait == "fixed"
    assert HidTransport(Device(None, clock), read_wait="short").read_wait == "short"
    with pytest.raises(ValueError):
        HidTransport(Device(None, clock), read_wait="none")


def test_a_status_poll_costs_34_ms_fixed_and_14_ms_short_and_a_byte_command_113_and_53(clock):
    def poll_and_command(mode):
        device, transport, flash = session(clock, mode)
        flash.identify()
        start = clock.t
        flash.status()
        poll = clock.t - start
        start = clock.t
        flash.program_page(SCRATCH, b"\x00")
        return round(poll * 1000, 1), round((clock.t - start) * 1000, 1), transport.short_reads

    assert poll_and_command("fixed") == (34.0, 112.8, 0)
    assert poll_and_command("short") == (14.0, 52.8, 4)


def test_short_applies_only_to_a_one_byte_isp_read_that_follows_a_clean_read(clock):
    device, transport, flash = session(clock, "short")
    assert flash.status() == 0 and transport.short_reads == 0  # the first read of a session listens 20 ms
    assert flash.status() == 0 and transport.short_reads == 1
    flash.read(0, 4096)  # data reads keep the 20 ms: the guard and the read-back are as before
    flash.identify()
    assert transport.short_reads == 1
    transport.write(0x01, b"\xe0")
    transport.read(0x01, 1)  # a register read through the bridge channel: 20 ms
    assert transport.short_reads == 1
    assert flash.status() == 0 and transport.short_reads == 2


def test_the_5_ms_listen_after_the_reply_is_kept_in_both_modes(clock):
    for mode in HidTransport.READ_WAITS:
        device, transport, flash = session(clock, mode, {2: ("after", 0.004, 0x00)})
        flash.status()
        with pytest.raises(OSError, match="extra report"):
            flash.status()
        assert transport.read_wait == "fixed"


# -- one read, each fault -------------------------------------------------------------------------


@pytest.mark.parametrize("mode", HidTransport.READ_WAITS)
def test_a_late_reply_is_waited_for_and_is_the_right_one(clock, mode):
    device, transport, flash = session(clock, mode, {2: ("late", 1.5)})
    flash._command(b"\x06")  # write enable: the true status is 02
    assert flash.status() == 2 and flash.status() == 2 and flash.status() == 2
    assert device.pending == [] and transport.read_wait == mode


@pytest.mark.parametrize("mode", HidTransport.READ_WAITS)
@pytest.mark.parametrize("fault", [("never",), ("empty",)])
def test_no_reply_or_a_report_without_data_is_a_timeout_and_the_next_reads_wait_in_full(clock, mode, fault):
    device, transport, flash = session(clock, mode, {2: fault})
    flash.status()
    start = clock.t
    with pytest.raises(TimeoutError):
        flash.status()
    assert clock.t - start > 3.0  # the same deadline
    assert device.frames[-1][5] == 0x12  # the SPI transaction was closed
    assert transport.read_wait == "fixed"
    start = clock.t
    assert flash.status() == 0 and flash.status() == 0
    assert clock.t - start == pytest.approx(2 * 0.034)


@pytest.mark.parametrize("mode", HidTransport.READ_WAITS)
def test_a_stale_report_already_queued_is_dropped_not_returned(clock, mode):
    device, transport, flash = session(clock, mode, {3: ("queued", 0x00)})
    flash._command(b"\x06")  # the chip says 02; the stale report says 00 ("finished", "not enabled")
    assert [flash.status() for _ in range(4)] == [2, 2, 2, 2]
    assert device.pending == []
    assert transport.read_wait == "fixed"  # short: one unasked report ends it for the session
    assert transport.short_reads == (1 if mode == "short" else 0)


@pytest.mark.parametrize("mode", HidTransport.READ_WAITS)
@pytest.mark.parametrize("stale", [0x00, 0x02])
def test_a_stale_report_ahead_of_the_reply_is_an_error_never_a_status(clock, mode, stale):
    device, transport, flash = session(clock, mode, {3: ("stale_first", stale)})
    flash.status(), flash.status()
    with pytest.raises(OSError, match="extra report"):
        flash._wait(0xFF, stale)  # would return if the stale byte were believed
    assert transport.read_wait == "fixed" and device.pending == []


def test_the_one_difference_short_stops_where_fixed_drops_a_report_12_to_20_ms_late(clock):
    """An unasked report 13 ms after a clean reply: after the next poll's look at the queue, before its
    reply. Fixed drops it in its 20 ms. Short takes it first, then sees the real reply within 5 ms and
    refuses both: an error and a stop, not a wrong status."""
    fault = {2: ("after", 0.013, 0x00)}
    device, transport, flash = session(clock, "fixed", fault)
    flash._command(b"\x06")
    assert [flash.status() for _ in range(4)] == [2, 2, 2, 2]
    device, transport, flash = session(clock, "short", fault)
    flash._command(b"\x06")
    assert flash.status() == 2 and flash.status() == 2
    with pytest.raises(OSError, match="extra report"):
        flash.status()
    assert flash.status() == 2 and transport.read_wait == "fixed"


# -- the flasher: same frames, same retry, same stop ----------------------------------------------

# one-byte reads of the sector write: 1-3 the erase, 4-6 the first byte, 7-9 the second, 10-12 the third
FAULTS = [
    {},
    {5: ("late", 1.0)},  # the write-enable check of the first byte
    {6: ("late", 2.9)},  # "has the program finished"
    {2: ("never",)},  # the write-enable check of the erase
    {5: ("never",)},
    {6: ("empty",)},
    {9: ("never",), 20: ("never",)},  # a second failure during the second attempt
    {5: ("queued", 0x00)},
    {6: ("queued", 0x02)},
    {5: ("stale_first", 0x02)},
    {6: ("stale_first", 0x00)},
    {4: ("after", 0.002, 0x00)},
    {4: ("after", 0.008, 0x00)},
]


@pytest.mark.parametrize("faults", FAULTS, ids=lambda f: " ".join(f"{k}:{v[0]}" for k, v in f.items()) or "clean")
def test_the_flasher_sends_the_same_frames_and_ends_the_same_way_in_both_modes(clock, faults):
    fixed = write_sector(clock, "fixed", faults)
    short = write_sector(clock, "short", faults)
    assert short[:4] == fixed[:4]  # outcome, every frame in order, the sector on the chip, the journal notes
    outcome, _, sector, notes, transport = short
    kinds = {fault[0] for fault in faults.values()}
    if kinds & {"never", "empty"}:  # a timeout: the sector is retried, as before
        assert outcome == "done" and len(notes) == len(faults) and all(n[0] == "retry" for n in notes)
    elif kinds & {"stale_first"} or faults.get(4) == ("after", 0.002, 0x00):  # a framing error: stop, as before
        assert outcome.startswith("OSError: USB read failed") and notes == []
    else:
        assert outcome == "done" and notes == []
    if outcome == "done":
        assert sector == bytes(3) + b"\xff" * (layout.SECTOR - 3)
    assert transport.read_wait == ("short" if kinds <= {"late"} else "fixed")


def test_a_clean_sector_uses_the_short_wait_for_all_but_the_first_poll(clock):
    *_, transport = write_sector(clock, "short", nonff=8)
    assert transport.short_reads == 3 + 3 * 8 - 1  # the erase and eight bytes; the session's first read waits
