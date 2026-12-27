"""The value rules of a restore, the EDID check on unchanged blocks. No hardware."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # pytest runs with importlib mode: share the fake
from test_eeprom_backup import FakeMonitor, make_eeprom, monitor_for

from fwtool.eeprom import backup, regions, restore, validate
from fwtool.eeprom.manifest import Backup



def _factory_bytes(marker: int) -> bytes:
    return bytes([marker]) + bytes(0x3A)


def test_a_wrong_boot_marker_is_reported():
    assert validate.problems({"factory_bytes": _factory_bytes(0x27)}) == []
    found = validate.problems({"factory_bytes": _factory_bytes(0x26)})
    assert len(found) == 1 and "boot marker" in found[0]


def test_an_added_rule_applies_to_its_byte_only():
    rule = validate.Rule(offset=0x1D80, allowed=frozenset(range(4)), why="test rule")
    region = regions.BY_NAME["settings_picture"]
    data = bytearray(region.length)
    data[0x1D80 - region.start] = 3
    assert validate.problems({region.name: bytes(data)}, (rule,)) == []
    data[0x1D80 - region.start] = 4
    assert "0x1d80" in validate.problems({region.name: bytes(data)}, (rule,))[0]
    assert validate.problems({"settings_contrast": bytes(16)}, (rule,)) == []


def test_a_masked_byte_is_not_judged():
    rule = validate.Rule(offset=0x0C3B, allowed=frozenset(), why="never written anyway")
    assert validate.problems({"settings_flags_brightness": bytes(0xB0)}, (rule,)) == []


def test_an_erased_edid_block_is_refused_only_when_it_would_be_written():
    name, erased = "edid_dp_a_sdr_blk0", bytes([0xFF]) * 128
    restore.check_edid({name: erased}, {name: erased})
    with pytest.raises(restore.Refused, match="checksum"):
        restore.check_edid({name: erased}, {name: bytes(128)})


# The settings that can stop the monitor, written out here on their own.
RECORDS = [(i, w, 0x1CEB + i * 0x8C + w * 0x23) for i in range(4) for w in range(4)]
# field offset in the record, largest value a restore may write
FIELDS = [(1, 2), (9, 6), (0, 1)]


def _picture(offset: int, value: int) -> bytes:
    region = regions.BY_NAME["settings_picture"]
    data = bytearray(region.length)
    data[offset - region.start] = value
    return bytes(data)


@pytest.mark.parametrize("field,top", FIELDS)
def test_every_picture_record_is_checked(field, top):
    for i, w, record in RECORDS:
        offset = record + field
        for value in range(top + 1):
            assert validate.problems({"settings_picture": _picture(offset, value)}) == []
        for value in (top + 1, 0x80, 0xFF):
            found = validate.problems({"settings_picture": _picture(offset, value)})
            assert len(found) == 1, (i, w, value, found)
            assert f"{offset:#06x}" in found[0] and f"input {i} window {w}" in found[0]


def test_the_other_picture_bytes_are_not_judged():
    region = regions.BY_NAME["settings_picture"]
    data = bytearray([0xFF]) * region.length
    for _i, _w, record in RECORDS:
        for field, _top in FIELDS:
            data[record + field - region.start] = 0
    assert validate.problems({region.name: bytes(data)}) == []


def test_the_flag_rules_apply_if_the_flag_words_are_ever_written(monkeypatch):
    rules = [r for r in validate.RULES if r.offset == 0x0C3B]
    assert [(r.mask, r.allowed) for r in rules] == [(0x01, {0x01}), (0x20, {0x20})]
    name = "settings_flags_brightness"
    unmasked = regions.BY_NAME[name].model_copy(update={"masked": ()})
    monkeypatch.setitem(regions.BY_NAME, name, unmasked)
    data = bytearray(unmasked.length)
    assert "0x0c3b" in validate.problems({name: bytes(data)})[0]
    data[0] = 0x21
    assert validate.problems({name: bytes(data)}) == []


@pytest.mark.parametrize("offset,value", [(0x1CEC + 3 * 0x8C, 3), (0x1CF4, 7), (0x1CEB + 0x23, 2)])
def test_a_restore_with_a_bad_record_sends_nothing(tmp_path, offset, value):
    eeprom = make_eeprom()
    eeprom[offset] = value
    out = tmp_path / "b"
    backup.backup_eeprom(monitor_for(FakeMonitor(eeprom=eeprom)), out)
    dev = FakeMonitor()  # holds good values and differs from the backup in other regions too
    dev.eeprom[0x1F1B] ^= 1
    with pytest.raises(restore.Refused, match=f"{offset:#06x}"):
        restore.make_plan(monitor_for(dev), Backup.load(out), ["settings_contrast", "settings_picture"])
    assert dev.payloads == [] and dev.writes == []


SETTINGS_BYTES = [*((base + i, 100) for base in (0x0C89, 0x0C99, 0x0CE4) for i in range(4)),
                  (0x0C56, 2), (0x0C58, 3), (0x0C59, 3)]
CONTRAST_BYTES = [(0x1F1B + i, 100) for i in range(16)]


@pytest.mark.parametrize("offset,top", SETTINGS_BYTES + CONTRAST_BYTES)
def test_brightness_contrast_layout_and_inputs_are_checked(offset, top):
    name = "settings_contrast" if offset >= 0x1F1B else "settings_flags_brightness"
    region = regions.BY_NAME[name]
    for value, broken in ((0, False), (top, False), (top + 1, True), (0xFF, True)):
        data = bytearray(region.length)
        data[offset - region.start] = value
        found = validate.problems({region.name: bytes(data)})
        assert bool(found) is broken and (not broken or f"{offset:#06x}" in found[0]), found
