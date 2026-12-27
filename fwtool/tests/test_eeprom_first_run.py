"""Failure modes of the first real EEPROM backup, against a fake monitor. No hardware.

Whatever goes wrong, the read-only backup must never send a write (C0 02), a factory-mode change
(C0 11), an F0 frame or a bank select other than 0 and 1; must never leave a .bin whose bytes differ
from the monitor's; and must leave a manifest that says it is incomplete. See
.
"""

import json
import sys
from pathlib import Path

from fwtool import usb_bridge
import pytest

sys.path.insert(0, str(Path(__file__).parent))  # pytest runs with importlib mode: share the fake
from test_eeprom_backup import FakeMonitor, make_eeprom, monitor_for

from fwtool.eeprom import backup, regions
from fwtool.eeprom.device import BankNotSelected, GateClosed
from fwtool.eeprom.protocol import BadReply

READ_ONLY = {b"\xc0\x09", b"\xc8\x02", b"\x01\xc9"}


@pytest.fixture(autouse=True)
def short_timeouts(monkeypatch):
    """A lost reply would otherwise wait 3 s per try, 25 tries per read."""
    real = usb_bridge.report_read
    monkeypatch.setattr(usb_bridge, "report_read",
                        lambda dev, channel, length, timeout_ms=3000: real(dev, channel, length, 2))


class FaultyMonitor(FakeMonitor):
    """FakeMonitor plus faults, each on the Nth C0 09 request (1-based, counting retries)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.fault = None  # "silent", "checksum", "dropped", "repeated", "disconnect"
        self.fault_from = None  # first read request that is faulty
        self.fault_count = None  # how many consecutive requests (None: all from then on)
        self.read_requests = 0

    def _faulty(self) -> bool:
        if self.fault is None or self.read_requests < self.fault_from:
            return False
        return self.fault_count is None or self.read_requests < self.fault_from + self.fault_count

    def _request(self, wire):
        p = wire[2:-1]
        is_read = p[:2] == b"\xc0\x09"
        if is_read:
            self.read_requests += 1
        if is_read and self._faulty() and self.fault == "disconnect":
            raise OSError("device disconnected")
        super()._request(wire)
        if not (is_read and self._faulty()):
            return
        raw = self.pending
        if self.fault == "silent":
            self.pending = b""  # the bridge returns nothing: report_read times out
        elif self.fault == "checksum":
            self.pending = raw[:-1] + bytes([raw[-1] ^ 0x10])
        elif self.fault == "dropped":
            self.pending = raw[:4] + raw[5:]  # one data byte lost, the checksum follows it
        elif self.fault == "repeated":
            self.pending = raw[:4] + raw[4:5] + raw[4:-1] + raw[-1:]  # a byte doubled

    def write(self, report):
        if self.fault == "silent" and report[1] == 0x93 and self._faulty_now():
            return  # no reply queued
        super().write(report)

    def _faulty_now(self) -> bool:
        return self._faulty() and self.pending == b""


def assert_nothing_but_reads(dev):
    assert {p[:2] for p in dev.payloads} <= READ_ONLY
    for offset, count in dev.reads:
        regions.check_read(offset, count)


def assert_bins_are_true(dev, out):
    for path in out.glob("*.bin"):
        assert ".UNVERIFIED." not in path.name
        region = regions.BY_NAME[path.stem]
        assert path.read_bytes() == bytes(make_eeprom()[region.start : region.end])


def run(dev, out):
    return backup.backup_eeprom(monitor_for(dev), out)


# -- transient faults are retried and the result is still exact --------------------------------


@pytest.mark.parametrize("fault", ["checksum", "dropped", "repeated"])
def test_transient_bad_replies_are_retried(tmp_path, fault):
    dev = FaultyMonitor()
    dev.fault, dev.fault_from, dev.fault_count = fault, 700, 3
    manifest = run(dev, tmp_path / "b")
    assert manifest.complete
    assert_nothing_but_reads(dev)
    assert_bins_are_true(dev, tmp_path / "b")


def test_a_lost_reply_is_retried(tmp_path):
    dev = FaultyMonitor()
    dev.fault, dev.fault_from, dev.fault_count = "silent", 900, 2
    assert run(dev, tmp_path / "b").complete
    assert_nothing_but_reads(dev)


# -- persistent faults stop the backup with nothing wrong on disk -------------------------------


@pytest.mark.parametrize("fault,error", [("checksum", BadReply), ("dropped", BadReply),
                                         ("repeated", BadReply), ("silent", TimeoutError)])
def test_persistent_fault_stops_and_marks_incomplete(tmp_path, fault, error):
    dev = FaultyMonitor()
    dev.fault, dev.fault_from = fault, 700
    with pytest.raises(error):
        run(dev, tmp_path / "b")
    assert_nothing_but_reads(dev)
    assert_bins_are_true(dev, tmp_path / "b")
    assert json.loads((tmp_path / "b" / "manifest.json").read_text())["complete"] is False
    assert dev.bank == 0 or dev.fault == "silent"  # the bank flag is reset when the bus answers


def test_fault_at_the_first_probe_creates_nothing(tmp_path):
    dev = FaultyMonitor()
    dev.fault, dev.fault_from = "silent", 1
    with pytest.raises(TimeoutError):
        run(dev, tmp_path / "b")
    assert not (tmp_path / "b").exists()
    assert_nothing_but_reads(dev)


def test_disconnect_mid_read(tmp_path):
    dev = FaultyMonitor()
    dev.fault, dev.fault_from = "disconnect", 2000
    with pytest.raises(OSError):
        run(dev, tmp_path / "b")
    manifest = json.loads((tmp_path / "b" / "manifest.json").read_text())
    assert manifest["complete"] is False
    assert_nothing_but_reads(dev)
    assert_bins_are_true(dev, tmp_path / "b")


# -- the second read disagrees -------------------------------------------------------------------


@pytest.mark.parametrize("region", [r.name for r in regions.REGIONS])
def test_a_wrong_byte_in_the_second_pass_is_never_saved(tmp_path, region):
    """Corrupt one byte of every region in turn, in pass 2 only: the bin must not appear."""
    dev = FakeMonitor()
    target = regions.BY_NAME[region]
    original = dev._request
    seen = []

    def corrupt(wire):
        original(wire)
        p = wire[2:-1]
        if p[:2] == b"\xc0\x09" and dev.bank << 16 | p[3] << 8 | p[4] == target.start:
            seen.append(1)
            if len(seen) == 2:  # the first read of pass 2
                raw = bytearray(dev.pending)
                raw[4] ^= 0x01
                raw[-1] ^= 0x01  # keep the checksum valid: the worst case, invisible per frame
                dev.pending = bytes(raw)

    dev._request = corrupt
    manifest = run(dev, tmp_path / "b")
    entry = manifest.ranges[region]
    assert not manifest.complete and not entry.verified and entry.differing_bytes == 1
    assert not (tmp_path / "b" / f"{region}.bin").exists()
    assert (tmp_path / "b" / f"{region}.pass1.UNVERIFIED.bin").exists()
    assert_nothing_but_reads(dev)


def test_bank_select_that_does_nothing_reads_only_allowlisted_offsets(tmp_path):
    dev = FakeMonitor()
    dev.ignore_bank = True
    with pytest.raises(BankNotSelected):
        run(dev, tmp_path / "b")
    assert_nothing_but_reads(dev)
    assert not (tmp_path / "b").exists()


def test_gate_closed_midway_stops(tmp_path):
    """Factory mode lost during the run (for example the monitor reset): the next read is null."""
    dev = FakeMonitor()
    original = dev._request

    def drop_gate(wire):
        if len(dev.reads) == 1500:
            dev.factory_mode = False
        original(wire)

    dev._request = drop_gate
    with pytest.raises(GateClosed):
        run(dev, tmp_path / "b")
    assert json.loads((tmp_path / "b" / "manifest.json").read_text())["complete"] is False
    assert_nothing_but_reads(dev)


def test_the_backup_command_cannot_send_factory_mode_or_writes(tmp_path, monkeypatch):
    for fault in (None, "checksum"):
        dev = FaultyMonitor()
        dev.fault, dev.fault_from = fault, 700
        try:
            run(dev, tmp_path / f"b-{fault}")
        except BadReply:
            pass
        assert all(p[:2] not in (b"\xc0\x02", b"\xc0\x11") and p[0] != 0xF0 for p in dev.payloads)


