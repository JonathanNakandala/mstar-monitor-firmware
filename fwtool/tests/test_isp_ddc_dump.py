"""Offline tests of the full flash read over HDMI, against a fake flash. No devices."""

import pytest

from fwtool import flashcopy, private
from fwtool.hdmi import dump as tool
from madeup import WHOLE


class Flash:
    def __init__(self, size, fail=()):
        self.data = bytes(i * 7 % 251 for i in range(size))
        self.fail, self.calls, self.address, self.read_ranges = set(fail), 0, None, []

    def transfer(self, chip, data, read=0):
        assert chip == 0x49
        self.calls += 1
        if self.calls - 1 in self.fail:
            raise OSError("NACK")
        if data[:2] == b"\x10\x03":
            self.address = int.from_bytes(data[2:], "big")
        else:
            assert data in (b"\x11", b"\x12"), "only a read, its data and the end are ever sent"
        if read:
            self.read_ranges.append((self.address, self.address + read))
        return self.data[self.address : self.address + read] if read else b""


def test_a_failed_read_is_retried_then_gives_up():
    flash = Flash(0x3000, fail={1})
    assert tool.read_checked(flash, 0x1000, 0x1000, lambda _: None) == flash.data[0x1000:0x2000]
    with pytest.raises(OSError, match="gave up"):
        tool.read_checked(Flash(0x3000, fail=range(100)), 0, 0x1000, lambda _: None)


class Monitor(Flash):
    """The flash of a whole made-up monitor, with the id and the reset."""

    def __init__(self, image=WHOLE, cut_at=None):
        super().__init__(1)
        self.data, self.cut_at, self.sent = image, cut_at, []

    def transfer(self, chip, data, read=0):
        assert chip == 0x49
        self.calls += 1
        if self.cut_at and self.calls > self.cut_at and data == b"\x11":
            self.cut_at = None
            raise KeyboardInterrupt
        if data[:2] == b"\x10\x03":
            self.address = int.from_bytes(data[2:], "big")
        else:
            assert data in (b"MSTAR", b"\x10\x9f", b"\x11", b"\x12", b"\x24"), data
            if data != b"\x11":
                self.sent.append(data)
            if data == b"\x10\x9f":
                self.address = None
        if not read:
            return b""
        return b"\xc2\x20\x18" if self.address is None else self.data[self.address : self.address + read]


def _backup(tmp_path, monitor):
    args = tool.argparse.Namespace(unit="desk", folder=tmp_path / "private", chunk=8192)
    return tool.run_backup(args, find=lambda: ("/dev/fake", monitor), sleep=lambda _: None)


def test_a_backup_over_hdmi_is_two_reads_and_ends_with_a_reset(tmp_path):
    monitor = Monitor()
    assert _backup(tmp_path, monitor) == 0
    (folder,) = (tmp_path / "private" / "desk" / "flash").iterdir()
    assert flashcopy.problems(folder) == [] and flashcopy.manifest(folder)["route"] == "hdmi"
    assert monitor.sent[-2:] == [b"\x12", b"\x24"]


def test_an_interrupted_backup_still_resets_and_is_no_backup(tmp_path):
    monitor = Monitor(cut_at=300)
    with pytest.raises(KeyboardInterrupt):
        _backup(tmp_path, monitor)
    assert monitor.sent[-1] == b"\x24"
    (folder,) = (tmp_path / "private" / "desk" / "flash").iterdir()
    assert flashcopy.problems(folder) and not list(folder.glob("*.bin"))


def test_a_monitor_whose_flash_would_not_start_is_not_reset(tmp_path, capsys):
    image = bytearray(WHOLE)
    image[0x33800:0x33900] = bytes(256)
    monitor = Monitor(bytes(image))
    with pytest.raises(flashcopy.BackupFailed, match="NOT a usable backup"):
        _backup(tmp_path, monitor)
    assert b"\x24" not in monitor.sent and "NOT restarted" in capsys.readouterr().err


def test_no_device_is_looked_for_in_a_bad_place(tmp_path):
    (tmp_path / ".git").mkdir()
    args = tool.argparse.Namespace(unit="desk", folder=tmp_path / "private", chunk=8192)
    with pytest.raises(private.PlaceRefused):
        tool.run_backup(args, find=lambda: pytest.fail("a device was looked for"))


def test_compare_finds_any_difference(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "SIZE", 0x23000)
    one, two = tmp_path / "a", tmp_path / "b"
    one.write_bytes(bytes(0x23000))
    two.write_bytes(bytes(0x23000))
    assert tool.differences(one, two) == []
    other = bytearray(0x23000)
    other[0x12600] = other[0x22FFF] = 1
    two.write_bytes(other)
    assert tool.differences(one, two) == [0x12600, 0x22FFF]
    assert "0x012000" in tool.report([0x12600])
