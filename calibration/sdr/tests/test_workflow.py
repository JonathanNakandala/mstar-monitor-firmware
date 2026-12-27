"""Backup, calibration, save and restore on the simulated monitor, and what each guard refuses."""

import json

import numpy as np
import pytest
from sdr import encode as enc
from sdr import score, slots, workflow
from sdr.checks import Clipped
from sdr.monitor import Monitor, Refused
from sdr.sim import SimMeter, SimMonitor, made_up_record, write_eeprom_backup
from sdr_support import SLOT, UNIT, Rig


# -- backups ------------------------------------------------------------------------------------

def test_a_backup_writes_no_calibration(tmp_path):
    rig = Rig(tmp_path)
    old = rig.backup()
    assert old.record == rig.record and not old.empty
    assert rig.writes == [] and rig.sim.saves == 0 and bytes(rig.sim.slots[SLOT]) == rig.original


def test_reads_alone_cannot_tell_an_empty_slot(tmp_path):
    rig = Rig(tmp_path, used=False)
    with pytest.raises(Refused, match="cannot say which"):
        rig.backup(record=False)
    assert not (tmp_path / "slot").exists()
    assert rig.backup("told", record=False, never_calibrated=True).empty
    assert rig.backup("known").empty, "the EEPROM backup says so by itself"


def test_a_slot_that_was_filled_after_the_eeprom_backup_is_noticed(tmp_path):
    rig = Rig(tmp_path, used=False)
    rig.sim.slots[SLOT] = made_up_record()
    with pytest.raises(Refused, match="empty in the EEPROM backup"):
        rig.backup()


def test_the_record_of_another_calibration_is_refused(tmp_path):
    rig = Rig(tmp_path)
    rig.sim.slots[SLOT][enc.POST.record_offset + 800] ^= 1
    with pytest.raises(Refused, match="differs from what the monitor reads"):
        rig.backup()


def test_an_eeprom_backup_must_be_complete_unchanged_and_of_this_monitor(tmp_path):
    rig = Rig(tmp_path)
    with pytest.raises(Refused, match="not 'other'"):
        slots.record_from_eeprom(rig.eeprom, SLOT, "other")
    with pytest.raises(Refused, match="unusable"):
        slots.record_from_eeprom(tmp_path / "missing", SLOT, UNIT)
    manifest = rig.eeprom / "manifest.json"
    good = manifest.read_text()
    manifest.write_text(json.dumps(json.loads(good) | {"complete": False}))
    with pytest.raises(Refused, match="never completed"):
        slots.record_from_eeprom(rig.eeprom, SLOT, UNIT)
    manifest.write_text(good)
    data = bytearray((rig.eeprom / "factory_grid.bin").read_bytes())  # not even the area that is used here
    data[0] ^= 1
    (rig.eeprom / "factory_grid.bin").write_bytes(data)
    with pytest.raises(Refused, match="does not match the manifest"):
        slots.record_from_eeprom(rig.eeprom, SLOT, UNIT)


def test_no_backup_or_a_changed_one_means_no_write(tmp_path):
    rig = Rig(tmp_path)
    with pytest.raises(Refused, match="unusable backup"):
        slots.load_backup(tmp_path / "missing", SLOT)
    old = rig.backup()
    with pytest.raises(Refused, match="not a verified backup of CAL1"):
        slots.load_backup(old.path, 1)
    (old.path / "sections.npz").write_bytes(b"changed")
    with pytest.raises(Refused, match="was changed"):
        slots.load_backup(old.path, SLOT)


# -- saving -------------------------------------------------------------------------------------

def test_calibrate_save_and_restore(tmp_path):
    rig = Rig(tmp_path)
    result = rig.calibrate(rig.backup())
    assert result["saved"] and result["within_limits"] and rig.sim.saves == 1
    saved = bytes(rig.sim.slots[SLOT])
    assert saved != rig.original and slots.holds_calibration(saved)
    assert saved[enc.RECORD_SIZE - 2] == rig.original[enc.RECORD_SIZE - 2], "bytes of no stage stay"
    assert rig.sim.slots[1] == bytearray(enc.RECORD_SIZE), "the other slot stays"
    assert not rig.monitor.writable and not rig.monitor.saving_allowed
    rig.restore()
    assert bytes(rig.sim.slots[SLOT]) == rig.original and rig.sim.saves == 2


def test_nothing_is_saved_unless_asked_for(tmp_path):
    rig = Rig(tmp_path)
    said = []
    result = rig.calibrate(rig.backup(), save=False, log=said.append)
    assert not result["saved"] and rig.sim.saves == 0 and enc.SAVE_FRAME not in rig.writes
    assert not any("SAVE" in p for p in rig.person.prompts)
    assert "Nothing was saved" in said[-1]
    slots.reload_slot(rig.monitor, SLOT, rig.person)
    assert bytes(rig.sim.staging) == rig.original, "a preview goes when the slot is loaded again"


@pytest.mark.parametrize("wrong", ["SAVE CAL2", "WRITE CAL2"])
def test_nothing_is_saved_without_the_typed_sentence(tmp_path, wrong):
    rig = Rig(tmp_path)
    old = rig.backup()
    rig.person.typed = lambda sentence: "y" if sentence == wrong else sentence
    said = []
    with pytest.raises(Refused, match="not confirmed"):
        rig.calibrate(old, log=said.append)
    assert rig.sim.saves == 0 and bytes(rig.sim.slots[SLOT]) == rig.original
    if wrong == "WRITE CAL2":
        assert rig.writes == []
    else:
        assert "Nothing was saved" in said[-1]
    count = len(rig.writes)
    with pytest.raises(Refused, match="not confirmed"):
        rig.restore()
    assert rig.sim.saves == 0
    if wrong == "WRITE CAL2":
        assert len(rig.writes) == count


def test_a_save_needs_the_eeprom_backup(tmp_path):
    rig = Rig(tmp_path)
    old = rig.backup()
    with pytest.raises(Refused, match="needs --eeprom-backup"):
        rig.calibrate(old, eeprom_record=None)
    plain = rig.backup("plain", record=False, is_calibrated=True)
    with pytest.raises(Refused, match="not made with this EEPROM backup"):
        rig.calibrate(plain, accept_partial_backup=True)
    other = bytearray(rig.record)
    other[enc.POST.record_offset] ^= 1
    with pytest.raises(Refused, match="not made with this EEPROM backup"):
        rig.calibrate(old, eeprom_record=bytes(other))
    empty = rig.backup("empty", record=False, never_calibrated=True)
    with pytest.raises(Refused, match="make both again"):
        rig.calibrate(empty)
    assert rig.writes == []


def test_a_preview_without_a_stored_record_has_to_be_accepted(tmp_path):
    rig = Rig(tmp_path)
    plain = rig.backup(record=False, is_calibrated=True)
    with pytest.raises(Refused, match="no stored record"):
        rig.calibrate(plain, save=False)
    assert rig.writes == []
    assert not rig.calibrate(plain, save=False, accept_partial_backup=True)["saved"]


def test_a_stage_that_was_off_stops_a_save_unless_accepted(tmp_path):
    rig = Rig(tmp_path, off=("gamma",))
    old = rig.backup()
    assert slots.switched_off(rig.record) == ["gamma"]
    with pytest.raises(Refused, match="switched off: gamma"):
        rig.calibrate(old)
    assert rig.writes == []
    assert rig.calibrate(old, accept_inexact_restore=True)["saved"]
    rig.restore()
    back = rig.sim.slots[SLOT]
    assert back[enc.GAMMA.record_flag] == 1, "no message switches it off"
    assert np.frombuffer(bytes(back), "<u2", 768, enc.GAMMA.record_offset)[255] == enc.GAMMA.scale, "pass-through, not zeros"


def test_an_empty_slot_can_be_filled_but_not_restored(tmp_path):
    rig = Rig(tmp_path, used=False)
    assert rig.calibrate(rig.backup())["saved"]
    record = rig.sim.slots[SLOT]
    assert record[slots.FLAG_COUNT] == sum(1 for b in record[: slots.FLAG_COUNT] if b == 1) == 6
    with pytest.raises(Refused, match="nothing to restore"):
        rig.restore()


def test_restore_rebuilds_an_erased_slot(tmp_path):
    rig = Rig(tmp_path)
    rig.sim.slots[SLOT][:15] = bytes(15)  # what a factory reset does
    rig.restore()
    assert bytes(rig.sim.slots[SLOT][:15]) == rig.original[:15]


def test_a_stale_backup_is_refused(tmp_path):
    rig = Rig(tmp_path)
    old = rig.backup()
    rig.sim.slots[SLOT][enc.POST.record_offset + 800] ^= 1
    with pytest.raises(Refused, match="no longer reads"):
        rig.calibrate(old)
    assert rig.writes == []


@pytest.mark.parametrize(("strict", "limits"), [(False, "LIMITS"), (True, "STRICT_LIMITS")])
def test_large_errors_stop_the_save(tmp_path, monkeypatch, strict, limits):
    rig = Rig(tmp_path)
    old = rig.backup()
    monkeypatch.setattr(score, limits, (0.0, 0.0))
    with pytest.raises(Refused, match="too large"):
        rig.calibrate(old, strict=strict)
    assert rig.sim.saves == 0
    assert rig.calibrate(old, strict=strict, accept_errors=True)["saved"]


def test_strict_is_tighter():
    good = {"mean_de2000": 1.2, "grey_max_de2000": 2.5}
    assert score.acceptable(good) and not score.acceptable(good, strict=True)


def test_the_preset_is_asked_again_after_the_sentence(tmp_path):
    """A save goes to whatever CAL preset is selected at that moment."""
    rig = Rig(tmp_path)
    old = rig.backup()

    def switch(sentence):
        if sentence.startswith("SAVE"):
            rig.sim.preset = 5  # someone chose CAL1 in the menu
        return sentence

    rig.person.typed = switch
    with pytest.raises(Refused, match="select Color Space > CAL2"):
        rig.calibrate(old)
    assert rig.sim.saves == 0


def test_a_save_that_does_not_read_back_says_what_to_do(tmp_path, monkeypatch):
    rig = Rig(tmp_path)
    old = rig.backup()
    real = Monitor.save

    def torn(monitor):
        real(monitor)
        rig.sim.slots[SLOT][enc.POST.record_offset + 10] ^= 1

    monkeypatch.setattr(Monitor, "save", torn)
    said = []
    with pytest.raises(Refused, match="mix of old and new. Run `restore`"):
        rig.calibrate(old, log=said.append)
    assert not any("Nothing was saved" in line for line in said)
    assert not rig.monitor.writable and not rig.monitor.saving_allowed


# -- measuring ----------------------------------------------------------------------------------

def test_unexpected_matrix_behaviour_stops_before_fitting(tmp_path, monkeypatch):
    rig = Rig(tmp_path)
    old = rig.backup()
    apply = rig.sim._apply_matrix

    def transposed():
        apply()
        rig.sim.hardware["matrix"] = rig.sim.hardware["matrix"].T

    monkeypatch.setattr(rig.sim, "_apply_matrix", transposed)
    with pytest.raises(Refused, match="matrix does not behave"):
        rig.calibrate(old)
    assert rig.sim.saves == 0


@pytest.mark.parametrize(("sim", "drift", "luminance", "message"), [
    ({"upstream_gain": 1.04}, 0.0, 120, "clipped"),
    ({"peak": 215.5}, 0.0, 210, "after correcting the white point"),
    ({}, 5e-4, 120, "drifted too much"),
])
def test_bad_readings_stop_the_calibration(tmp_path, sim, drift, luminance, message):
    rig = Rig(tmp_path, **sim)
    with pytest.raises(Refused, match=message):
        rig.calibrate(rig.backup(), luminance=luminance, meter=SimMeter(rig.sim, drift=drift))
    assert rig.sim.saves == 0


@pytest.mark.parametrize(("link", "patch"), [(8, 8), (8, 10)])
def test_an_eight_bit_setup_still_calibrates(tmp_path, link, patch):
    rig = Rig(tmp_path, link_bits=link)
    assert rig.calibrate(rig.backup(), luminance=210, meter=SimMeter(rig.sim, bits=patch))["within_limits"]


def test_find_brightness_takes_the_lowest_setting_that_reaches_the_target():
    class Fake:
        level = 0

        def write_level(self, sub, value):
            assert sub == enc.SUB_BRIGHTNESS
            self.level = value

        def read_level(self, sub):
            return self.level

        def measure(self, patches):
            return np.array([[0.0, 40 + 2.8 * self.level, 0.0]])

    fake = Fake()
    assert workflow.find_brightness(fake, fake, 210.0, log=lambda *_: None) == 66 and fake.level == 66
    assert workflow.find_brightness(fake, fake, 900.0, log=lambda *_: None) == 100


def test_contrast_goes_down_only_while_the_top_levels_clip(tmp_path, monkeypatch):
    seen, written, real_check, real_write = [], [], workflow.check_levels, Monitor.write_level

    def clip_once(meter, luminance, brightness):
        seen.append(dict(written)[enc.SUB_CONTRAST])
        assert enc.SUB_BRIGHTNESS in dict(written), "the levels go in before anything is measured for the fit"
        if len(seen) == 1:
            raise Clipped("top")
        return real_check(meter, luminance, brightness)

    def write_level(self, sub, value):
        written.append((sub, value))
        real_write(self, sub, value)

    monkeypatch.setattr(Monitor, "write_level", write_level)
    monkeypatch.setattr(workflow, "check_levels", clip_once)
    rig = Rig(tmp_path)
    result = rig.calibrate(rig.backup(), luminance=210, save=False, set_brightness=True)
    assert seen == [75, 73] and result["contrast_setting"] == 73


def test_the_simulated_eeprom_backup_passes_fwtools_own_check(tmp_path):
    from fwtool.eeprom import stored

    assert stored.load(write_eeprom_backup(tmp_path / "e", SimMonitor(), UNIT)).manifest.label == UNIT
