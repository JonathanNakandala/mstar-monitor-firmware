"""The slot manager's 8-byte record at 0x1ff10 in the EEPROM backup rules: backed up,
judged, never written. Offline, against the fake monitor."""

import struct
import sys
from pathlib import Path

import pytest

sys.path[:0] = [
    str(Path(__file__).resolve().parent),
]

from fwtool.eeprom import backup, regions, restore, validate  # noqa: E402
from fwtool.eeprom.manifest import Backup  # noqa: E402
from test_eeprom_backup import FakeMonitor, monitor_for  # noqa: E402

START, LENGTH = 0x1FF10, 8


def record(crc: int) -> bytes:
    """As manager_ab.s writes it: "LB", the inverted XOR of the CRC's halves, the CRC."""
    return b"LB" + struct.pack("<HI", ~(crc ^ crc >> 16) & 0xFFFF, crc)


def backed_up(tmp_path: Path, contents: bytes) -> tuple[Backup, FakeMonitor]:
    device = FakeMonitor()
    device.eeprom[START : START + LENGTH] = contents
    out = tmp_path / "backup"
    backup.backup_eeprom(monitor_for(device), out)
    return Backup.load(out), device


def test_the_record_sits_after_the_loaders_and_where_the_manager_keeps_it():
    from fwtool import slot

    region = regions.BY_NAME["manager_record"]
    assert (region.start, region.length, region.restorable) == (START, LENGTH, False)
    assert region.start == regions.BY_NAME["loader_record"].start + slot.BAN_EE_OFFSET
    assert validate.MANAGER_RECORD_MAGIC == slot.BAN_MAGIC


@pytest.mark.parametrize(
    "contents,state",
    [
        (b"\xff" * 8, "erased"),
        (record(0x12345678), "record"),
        (record(0), "record"),
        (record(0x12345678)[:4] + b"\x00" * 4, "torn"),
        (b"LB" + b"\x00" * 6, "torn"),
        (b"DELLDATA", "foreign"),
        (b"\x00" * 8, "foreign"),
    ],
)
def test_record_states(contents, state):
    assert validate.manager_record_state(contents) == state


def test_a_short_record_is_refused():
    with pytest.raises(ValueError, match="8 bytes"):
        validate.manager_record_state(b"LB")


@pytest.mark.parametrize("contents,warned", [(record(7), False), (b"DELLDATA", True)])
def test_it_is_backed_up_and_foreign_bytes_are_reported(tmp_path, contents, warned):
    saved, _ = backed_up(tmp_path, contents)
    assert saved.data("manager_record") == contents
    warning = saved.manifest.ranges["manager_record"].warning
    assert (warning is not None and "foreign" in warning) == warned


def test_it_is_never_written(tmp_path):
    with pytest.raises(restore.Refused, match="backup only"):
        restore.select_regions(["manager_record"])
    for offset in range(START, START + LENGTH):
        with pytest.raises(ValueError, match="backup only"):
            regions.check_write(offset, 1)
    device = FakeMonitor()
    monitor = monitor_for(device)
    monitor.writes_armed = True
    with pytest.raises(ValueError, match="backup only"):
        monitor.write_eeprom(START, b"\xff" * LENGTH)
    assert device.payloads == []


def test_reads_stay_inside_it_and_a_lost_bank_select_is_harmless():
    regions.check_read(START, LENGTH)
    for start, length in ((START, LENGTH + 1), (START - 1, 2)):
        with pytest.raises(ValueError, match="outside the allowlist"):
            regions.check_read(start, length)
    assert regions.region_of(START - 0x10000, LENGTH).name == "cal_slot0"
