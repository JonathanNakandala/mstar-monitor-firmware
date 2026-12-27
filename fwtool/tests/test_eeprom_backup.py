"""Offline tests for fwtool/eeprom against a fake monitor. No hardware."""

import json

import pytest

from fwtool.eeprom import backup, protocol, regions, restore
from fwtool.eeprom.config import Config
from fwtool.eeprom.device import BankNotSelected, GateClosed, Monitor
from fwtool.eeprom.manifest import MANIFEST, Backup, BackupError, sha256

FIRMWARE = 0x0101


def make_eeprom() -> bytearray:
    data = bytearray((i * 7 + (i >> 8) * 3 + (i >> 16) * 11) & 0xFF for i in range(0x20000))
    data[0x0C00] = restore.BOOT_MARKER
    for i in range(4):  # picture records a restore accepts: first byte, 1D table, preset
        for w in range(4):
            record = 0x1CEB + i * 0x8C + w * 0x23
            data[record], data[record + 1], data[record + 9] = 0, 2, 0
    for base in (0x0C89, 0x0C99, 0x0CE4):  # brightness, layout and inputs a restore accepts
        data[base : base + 4] = bytes([75] * 4)
    data[0x0C56], data[0x0C58], data[0x0C59] = 0, 1, 3
    data[0x1F1B : 0x1F1B + 16] = bytes([75] * 16)
    for start in (0x9792, 0x1357E):  # valid slot headers: one flag, count 1
        data[start : start + 15] = bytes([1] + [0] * 13 + [1])
    return data


def reply(body: bytes) -> bytes:
    raw = bytes([0x6E, 0x80 | len(body)]) + body
    checksum = 0x50
    for byte in raw:
        checksum ^= byte
    return raw + bytes([checksum])


class FakeMonitor:
    """A HID device that behaves as the firmware analysis says the monitor does."""

    def __init__(self, factory_mode=True, eeprom=None):
        self.eeprom = eeprom if eeprom is not None else make_eeprom()
        self.factory_mode = factory_mode
        self.bank, self.pending, self.queue = 0, b"", []
        self.payloads, self.reads, self.writes = [], [], []
        self.firmware = FIRMWARE
        self.ignore_bank = False
        self.stuck_at = None  # an offset whose writes do not stick
        self.flaky_read = None  # number of the C0 09 whose data is corrupted
        self.failing_at = None

    def write(self, report):
        report = report[1:]  # report ID
        if report[0] == 0x92:
            assert report[1] == 0x37 and report[3] == 0
            self._request(bytes(report[4 : 4 + report[2]]))
        elif report[0] == 0x93:
            length = int.from_bytes(report[2:6], "little")
            data = (self.pending + bytes(length))[:length]
            self.queue.append(bytes([0x94, 0x37, len(data), 0]) + data)

    def read(self, size, timeout=0):
        return self.queue.pop(0) if self.queue else b""

    def _request(self, wire):
        assert wire == protocol.frame(wire[2:-1])
        p = wire[2:-1]
        self.payloads.append(p)
        self.pending = reply(b"")
        if p[:3] == b"\xc8\x02\xe1":
            if not self.ignore_bank:
                self.bank = p[4]
        elif p[:2] == b"\xc0\x09" and self.factory_mode:
            n, offset = p[2], self.bank << 16 | p[3] << 8 | p[4]
            self.reads.append((offset, n))
            data = bytearray(self.eeprom[offset : offset + n])
            if len(self.reads) == self.flaky_read:
                data[0] ^= 1
            if offset == self.failing_at:
                data[:3] = p[2:]
            self.pending = reply(b"\xc1\x09" + data)
        elif p[:2] == b"\xc0\x02" and self.factory_mode:
            n, offset = p[2], self.bank << 16 | p[3] << 8 | p[4]
            assert n == len(p[5:])
            self.writes.append((offset, bytes(p[5:])))
            if offset != self.stuck_at:
                self.eeprom[offset : offset + n] = p[5:]
            self.pending = reply(protocol.WRITE_ACK)
        elif p[:2] == b"\xc0\x11":
            self.factory_mode = p[2] == 3
            self.pending = reply(bytes([0xC1, 0x11, 3 if self.factory_mode else 0]))
        elif p[0] == 0x01:
            value = self.firmware if p[1] == 0xC9 else 63
            self.pending = reply(bytes([0x02, 0, p[1], 0, 0, 100, value >> 8, value & 0xFF]))
        elif p[0] == 0xF1:
            self.pending = reply(b"\x00")


FAST = Config(reply_delay=0, write_delay=0, factory_delay=0)


def monitor_for(dev):
    monitor = Monitor(dev, FAST)
    monitor.open()
    return monitor


def yes(prompt):
    return prompt.split("Type ")[1].split(" to continue")[0]


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    """One full backup, shared by the restore tests (they never modify it)."""
    out = tmp_path_factory.mktemp("eeprom") / "b"
    backup.backup_eeprom(monitor_for(FakeMonitor()), out)
    return Backup.load(out)


# -- regions ---------------------------------------------------------------------------------


def test_regions_do_not_overlap_each_other_or_the_denylist():
    spans = sorted(regions.REGIONS, key=lambda r: r.start)
    assert all(a.end <= b.start for a, b in zip(spans, spans[1:]))
    for region in regions.REGIONS:
        for denied in regions.DENYLIST:
            assert not denied.overlaps(region.start, region.length)


@pytest.mark.parametrize("start,length", [
    (0x0000, 1), (0x0417, 1), (0x0020, 32), (0x0600, 32), (0x0A17, 1), (0x0CEB, 1),
    (0x0D75, 1), (0x0CEA, 2), (0x0D4A, 2),
])
def test_denylist(start, length):
    with pytest.raises(regions.Denied):
        regions.check_read(start, length)
    with pytest.raises(regions.Denied):
        regions.check_write(start, length)
    with pytest.raises(ValueError):
        regions.Region(name="x", start=start, length=length)


def test_required_coverage():
    for start, end in ((0x8707, 0x9791), (0x1D36A, 0x1D377), (0x17EB, 0x1AEA),
                       (0x9792, 0x1D369)):
        for offset in range(start, end + 1):
            regions.check_read(offset, 1)


@pytest.mark.parametrize("offset", [0x0C01, 0x0C04, 0x0C3B, 0x0C42, 0x9691, 0x9791, 0x1F2B])
def test_never_written(offset):
    with pytest.raises(ValueError):
        regions.check_write(offset, 1)


@pytest.mark.parametrize("payload_call", [
    lambda m: m.read_eeprom(0x0000, 32),
    lambda m: m.read_eeprom(0x0CEB, 1),
    lambda m: m.get_vcp(0x04),
    lambda m: m.write_eeprom(0x1F1B, b"\x00"),  # not armed
    lambda m: m.set_factory_mode(True),  # not armed
])
def test_device_refuses(payload_call):
    dev = FakeMonitor()
    with pytest.raises((ValueError, PermissionError)):
        payload_call(monitor_for(dev))
    assert dev.payloads == []


def test_armed_write_still_refuses_denied():
    dev = FakeMonitor()
    monitor = monitor_for(dev)
    monitor.writes_armed = True
    for offset in (0x0000, 0x0600, 0x0CEB, 0x0C3B):
        with pytest.raises(ValueError):
            monitor.write_eeprom(offset, b"\x00")
    assert dev.payloads == []


# -- backup ----------------------------------------------------------------------------------


def test_full_backup(saved):
    eeprom = make_eeprom()
    assert saved.manifest.complete and saved.manifest.firmware == FIRMWARE
    for region in regions.REGIONS:
        assert saved.data(region.name) == eeprom[region.start : region.end]
    assert saved.manifest.ranges["cal_slot0"].record_header_valid


def test_backup_sends_only_reads_and_bank_selects(tmp_path):
    dev = FakeMonitor()
    backup.backup_eeprom(monitor_for(dev), tmp_path / "b")
    assert {p[:2] for p in dev.payloads} == {b"\xc0\x09", b"\xc8\x02", b"\x01\xc9"}
    for offset, count in dev.reads:
        regions.check_read(offset, count)
    assert dev.bank == 0


def test_gate_closed_sends_one_probe_and_saves_nothing(tmp_path):
    dev = FakeMonitor(factory_mode=False)
    with pytest.raises(GateClosed):
        backup.backup_eeprom(monitor_for(dev), tmp_path / "b")
    assert dev.payloads == [protocol.BANK_FRAMES[0], protocol.read_payload(0x0C00, 1)]
    assert not (tmp_path / "b").exists()


def test_failed_bank_select_stops_before_any_denied_read(tmp_path):
    dev = FakeMonitor()
    dev.ignore_bank = True
    with pytest.raises(BankNotSelected):
        backup.backup_eeprom(monitor_for(dev), tmp_path / "b")
    for offset, count in dev.reads:
        regions.check_read(offset, count)


def test_disagreeing_passes_are_not_verified(tmp_path):
    dev = FakeMonitor()
    dev.flaky_read = 500
    manifest = backup.backup_eeprom(monitor_for(dev), tmp_path / "b")
    bad = [name for name, entry in manifest.ranges.items() if not entry.verified]
    assert not manifest.complete and len(bad) == 1
    assert not (tmp_path / "b" / f"{bad[0]}.bin").exists()


def test_echoed_request_is_rejected(tmp_path):
    dev = FakeMonitor()
    dev.failing_at = 0x1F5B
    with pytest.raises(protocol.BadReply):
        backup.backup_eeprom(monitor_for(dev), tmp_path / "b")
    assert not json.loads((tmp_path / "b" / "manifest.json").read_text())["complete"]


def test_values_backup_needs_no_factory_mode(tmp_path):
    dev = FakeMonitor(factory_mode=False)
    values = backup.backup_values(monitor_for(dev), tmp_path / "v", dell=True)
    assert values["vcp"]["10"]["current"] == 63
    assert all(p[0] in (0x01, 0xF1) for p in dev.payloads)


def test_changed_backup_file_is_rejected(tmp_path):
    backup.backup_eeprom(monitor_for(FakeMonitor()), tmp_path / "b")
    (tmp_path / "b" / "settings_contrast.bin").write_bytes(bytes(16))
    with pytest.raises(BackupError):
        Backup.load(tmp_path / "b").data("settings_contrast")


# -- restore ---------------------------------------------------------------------------------


def damaged(*offsets):
    eeprom = make_eeprom()
    for offset in offsets:
        eeprom[offset] ^= 0xFF
    return FakeMonitor(eeprom=eeprom)


def test_plan_writes_nothing_and_skips_masked_bytes(saved):
    dev = damaged(0x0C3B, 0x0C50, 0x0C51)
    plan = restore.make_plan(monitor_for(dev), saved, ["settings_flags_brightness"])
    assert [(c.offset, len(c.new)) for c in plan.changes] == [(0x0C50, 2)]
    assert dev.writes == []


def test_restore_writes_only_differences_and_markers_last(saved, tmp_path):
    offsets = (0x9792, 0x9792 + 0x100, 0x12000, 0x0C00, 0x0C20)
    dev = damaged(*offsets)
    monitor = monitor_for(dev)
    plan = restore.make_plan(monitor, saved, ["cal_slot0", "factory_bytes"])
    restore.apply(monitor, plan, tmp_path / "r", yes)
    assert dev.eeprom == make_eeprom()
    written = [offset for offset, _ in dev.writes]
    assert sorted(written) == sorted(offsets)
    assert set(written[-2:]) == {0x9792, 0x0C00}
    assert not monitor.writes_armed
    assert (tmp_path / "r" / "diff.json").exists()
    assert (tmp_path / "r" / "cal_slot0.before.bin").exists()


def test_long_runs_are_split_and_verified(saved, tmp_path):
    offsets = range(0xFFF0, 0x10030)  # crosses the 64 KiB boundary inside slot 0
    dev = damaged(*offsets)
    monitor = monitor_for(dev)
    restore.apply(monitor, restore.make_plan(monitor, saved, ["cal_slot0"]), tmp_path / "r", yes)
    assert dev.eeprom == make_eeprom()
    assert all(len(data) <= 16 for _, data in dev.writes)
    assert sum(len(data) for _, data in dev.writes) == len(offsets)


def test_stops_on_first_mismatch(saved, tmp_path):
    dev = damaged(0x1F1B, 0x1F1D, 0x1F1F)
    dev.stuck_at = 0x1F1D
    monitor = monitor_for(dev)
    plan = restore.make_plan(monitor, saved, ["settings_contrast"])
    with pytest.raises(restore.Refused, match="mismatch"):
        restore.apply(monitor, plan, tmp_path / "r", yes)
    assert [offset for offset, _ in dev.writes] == [0x1F1B, 0x1F1D]
    assert not monitor.writes_armed


def test_not_confirmed_writes_nothing(saved, tmp_path):
    dev = damaged(0x1F1B)
    monitor = monitor_for(dev)
    plan = restore.make_plan(monitor, saved, ["settings_contrast"])
    with pytest.raises(restore.Refused):
        restore.apply(monitor, plan, tmp_path / "r", lambda _prompt: "no")
    assert dev.writes == []


def test_bank_lost_before_a_write_stops(saved, tmp_path):
    dev = damaged(0x12000)
    monitor = monitor_for(dev)
    plan = restore.make_plan(monitor, saved, ["cal_slot0"])
    dev.ignore_bank = True
    with pytest.raises(BankNotSelected):
        restore.apply(monitor, plan, tmp_path / "r", yes)
    assert dev.writes == []


@pytest.mark.parametrize("names", [[], ["unidentified_9691"], ["nonsense"]])
def test_refused_region_lists(saved, names):
    dev = FakeMonitor()
    with pytest.raises(restore.Refused):
        restore.make_plan(monitor_for(dev), saved, names)
    assert dev.payloads == []


def test_other_firmware_is_refused(saved):
    dev = FakeMonitor()
    dev.firmware = 0x0102
    with pytest.raises(restore.Refused, match="firmware"):
        restore.make_plan(monitor_for(dev), saved, ["settings_contrast"])


def test_other_unit_is_refused(saved):
    dev = damaged(0x1F5B)  # factory grid differs and is not being restored
    with pytest.raises(restore.Refused, match="factory_grid"):
        restore.make_plan(monitor_for(dev), saved, ["settings_contrast"])
    assert dev.writes == []


def test_nothing_matching_is_refused(saved):
    dev = damaged(0x0C11, 0x1F5B, 0x8707)
    with pytest.raises(restore.Refused, match="belongs"):
        restore.make_plan(monitor_for(dev), saved,
                          ["factory_bytes", "factory_grid", "factory_tables"])


def test_damaged_factory_region_can_be_restored(saved, tmp_path):
    dev = damaged(0x8707)
    monitor = monitor_for(dev)
    plan = restore.make_plan(monitor, saved, ["factory_tables"])
    restore.apply(monitor, plan, tmp_path / "r", yes)
    assert dev.eeprom == make_eeprom()


def test_bad_boot_marker_in_backup_is_refused(tmp_path):
    eeprom = make_eeprom()
    eeprom[0x0C00] = 0
    backup.backup_eeprom(monitor_for(FakeMonitor(eeprom=eeprom)), tmp_path / "b")
    with pytest.raises(restore.Refused, match="marker"):
        restore.make_plan(monitor_for(FakeMonitor()), Backup.load(tmp_path / "b"),
                          ["factory_bytes"])


# -- factory mode and command line -------------------------------------------------------------


# -- DisplayPort EDID extension blocks ---------------------------------------------------------


def test_edid_regions_are_only_blocks_of_the_two_sdr_slots():
    """What the allowlist gained: blocks 0 and 1 of DP slots 1 and 5, nothing else of slots."""
    added = [r for r in regions.REGIONS if r.name.startswith("edid_")]
    assert [(r.start, r.length) for r in added] == [
        (0x0EB2, 0x80), (0x0F32, 0x80), (0x12B2, 0x80), (0x1332, 0x80)]
    assert [r.start for r in added] == [0x0DB2 + 0x100 * n + 0x80 * b for n in (1, 5)
                                        for b in (0, 1)]
    assert [r.write_last[0].start for r in added] == [0x0F31, 0x0FB1, 0x1331, 0x13B1]
    for n in range(8):
        base = 0x0DB2 + 0x100 * n
        for block in (0, 0x80):
            if n in (1, 5):
                regions.check_write(base + block, 16)
            else:
                with pytest.raises(ValueError):
                    regions.check_write(base + block, 16)
    for offset in (0x0EB1, 0x0FB2, 0x12B1, 0x13B2):
        with pytest.raises(ValueError):
            regions.check_write(offset, 1)


def _good_block0():
    block = bytearray(128)
    block[:8] = regions.EDID_HEADER
    block[18] = 1
    block[127] = (-sum(block)) % 256
    return bytes(block)


def test_edid_block_guard():
    good = _good_block0()
    assert regions.edid_block_problem("edid_dp_a_sdr_blk0", good) is None
    assert regions.edid_block_problem("cal_slot0", b"anything") is None
    bad_sum = good[:-1] + bytes([good[-1] ^ 1])
    assert "checksum" in regions.edid_block_problem("edid_dp_a_sdr_blk0", bad_sum)
    assert "128" in regions.edid_block_problem("edid_dp_b_sdr_blk0", good[:-1])
    no_header = bytearray(good)
    no_header[1] = 0
    no_header[127] = (-sum(no_header[:127])) % 256  # checksum right, header wrong
    assert "header" in regions.edid_block_problem("edid_dp_a_sdr_blk0", bytes(no_header))
    ext = bytearray(128)
    ext[0] = 0x02
    ext[127] = (-sum(ext)) % 256
    assert regions.edid_block_problem("edid_dp_a_sdr_ext", bytes(ext)) is None
    assert "tag" in regions.edid_block_problem("edid_dp_a_sdr_ext", bytes(128)[:127] + b"\0")


def test_restore_refuses_block0_with_a_wrong_checksum(tmp_path):
    eeprom = make_eeprom()
    eeprom[0x0EB2 : 0x0EB2 + 128] = _good_block0()
    dev = FakeMonitor(eeprom=eeprom)
    backup.backup_eeprom(monitor_for(dev), tmp_path / "b")
    saved = Backup.load(tmp_path / "b")
    assert restore.load_wanted(saved, restore.select_regions(["edid_dp_a_sdr_blk0"]))
    bad = _good_block0()[:-1] + bytes([_good_block0()[-1] ^ 0x55])
    (tmp_path / "b" / "edid_dp_a_sdr_blk0.bin").write_bytes(bad)
    manifest = saved.manifest.model_copy(deep=True)
    manifest.ranges["edid_dp_a_sdr_blk0"].sha256 = sha256(bad)
    (tmp_path / "b" / MANIFEST).write_text(manifest.model_dump_json(indent=2, exclude_none=True))
    with pytest.raises(restore.Refused, match="checksum"):
        restore.load_wanted(Backup.load(tmp_path / "b"),
                            restore.select_regions(["edid_dp_a_sdr_blk0"]))


def test_loader_record_is_read_and_never_written(saved):
    assert saved.data("loader_record") == make_eeprom()[0x1FF00:0x1FF06]
    regions.check_read(0x1FF00, 6)
    for offset in range(0x1FF00, 0x1FF06):
        with pytest.raises(ValueError, match="backup only"):
            regions.check_write(offset, 1)
    with pytest.raises(ValueError, match="outside the allowlist"):
        regions.check_read(0x1FF00, 7)
    with pytest.raises(restore.Refused, match="backup only"):
        restore.select_regions(["loader_record"])
    # a lost bank select lands in an allowlisted region of bank 0
    assert regions.region_of(0x1FF00 - 0x10000, 6).name == "cal_slot0"


def test_armed_monitor_refuses_to_write_the_loader_record():
    dev = FakeMonitor()
    monitor = monitor_for(dev)
    monitor.writes_armed = True
    with pytest.raises(ValueError, match="backup only"):
        monitor.write_eeprom(0x1FF00, b"\xff" * 6)
    assert dev.payloads == []
