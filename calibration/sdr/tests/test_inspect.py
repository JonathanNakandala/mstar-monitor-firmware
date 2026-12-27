"""Explaining a backup, on backups of the simulated monitor."""

from xml.etree import ElementTree

import numpy as np
import pytest
from fwtool.eeprom import regions
from fwtool.eeprom.manifest import MANIFEST, Manifest, sha256
from sdr import __main__ as cli
from sdr import describe, fit, interpret, slots
from sdr import encode as enc
from sdr.monitor import Refused
from sdr.sim import PANEL_PRIMARIES, PANEL_WHITE
from sdr.targets import PRIMARIES
from sdr_support import SLOT, UNIT, Rig

PANEL = interpret.Panel(primaries=PANEL_PRIMARIES, white=PANEL_WHITE, source="simulated")


@pytest.fixture(scope="module")
def calibrated(tmp_path_factory):
    """A simulated CAL2 calibrated to Display P3: (its backup by messages, an EEPROM backup)."""
    from sdr.sim import write_eeprom_backup

    path = tmp_path_factory.mktemp("cal")
    rig = Rig(path)
    rig.calibrate(rig.backup())
    eeprom = write_eeprom_backup(path / "after", rig.sim, UNIT)
    return rig.backup("after-slot", record=False, is_calibrated=True).path, eeprom


def changed(eeprom, out, name: str, edit) -> object:
    """A copy of an EEPROM backup with one area edited and its checksum right."""
    out.mkdir()
    manifest = Manifest.model_validate_json((eeprom / MANIFEST).read_text())
    for region in regions.REGIONS:
        data = bytearray((eeprom / f"{region.name}.bin").read_bytes())
        if region.name == name:
            edit(data)
            manifest.ranges[name].sha256 = sha256(bytes(data))
        (out / f"{region.name}.bin").write_bytes(data)
    (out / MANIFEST).write_text(manifest.model_dump_json())
    return out


def identity_slot(**changes) -> interpret.Slot:
    base = fit.identity()
    sections = dict(base.codes(), matrix=np.array(enc.matrix_codes(np.eye(3))), brightness=np.array(60), contrast=np.array(75))
    return interpret.Slot(label="test", slot=1, sections=sections | changes)


def test_pass_through_is_no_calibration():
    report = interpret.analyse(identity_slot(), PANEL)
    assert all(c.identity for c in report.curves.values()) and report.matrix.identity
    assert "Pass-through" in report.verdict and report.matrix.target == "the panel's own primaries"
    assert report.grey.white_xy == pytest.approx(PANEL_WHITE, abs=1e-4)
    assert report.grey.power == pytest.approx(2.2, abs=0.01)


def test_a_saved_calibration_is_described(calibrated):
    slot = interpret.load_backup_dir(calibrated[0])
    report = interpret.analyse(slot, PANEL)
    assert "measured calibration" in report.verdict
    assert report.curves["degamma"].nearest == "sRGB decode" and report.curves["gamma"].nearest == "sRGB encode"
    assert report.matrix.target == "Display P3 / DCI-P3"
    assert report.matrix.mapped_white == pytest.approx([0.3127, 0.3290], abs=0.002)
    for c, wanted in enumerate(PRIMARIES["display-p3"][1:], 1):
        assert report.matrix.mapped[c] == pytest.approx(wanted, abs=0.002)
    text = describe.render(slot, report)
    assert "NOT in this backup" in text and "source: simulated" in text and "uniformity grid: not readable" in text


def test_broken_curves_are_counted():
    codes = fit.identity().codes()["final"].copy()
    codes[0, 500] = 0
    codes[1, -20:] = codes[1, -20]
    codes[2, :8] = 0
    curve = interpret.analyse_curve("final", codes)
    assert [c.falls for c in curve.channels] == [1, 0, 0]
    assert curve.channels[1].flat_end == 19 and curve.channels[2].flat_start == 7
    assert "Not a usable calibration: final" in interpret.analyse(identity_slot(final=codes), PANEL).verdict


def test_zeroed_memory_is_not_a_calibration():
    slot = identity_slot(matrix=np.zeros(9), **{n: np.zeros((3, t.entries), np.uint16) for n, t in enc.TABLES.items()})
    report = interpret.analyse(slot, PANEL)
    assert "Not a usable calibration" in report.verdict and report.matrix.mapped is None
    describe.render(slot, report)


def test_the_stored_record_gives_switches_grid_and_date(calibrated, tmp_path):
    def grid(data):
        data[enc.RECORD_SIZE : enc.RECORD_SIZE + 2] = interpret.GRID_LENGTH.to_bytes(2, "little")

    def date(data):
        data[7:] = bytes([26, 1, 2, 3, 4, 0, 0])

    reads, eeprom = calibrated
    eeprom = changed(changed(eeprom, tmp_path / "a", "cal_slot1", grid), tmp_path / "b", "cal_summaries", date)
    alone = interpret.load_eeprom(eeprom, SLOT)
    assert all(alone.enabled(n) for n in interpret.FLAG_NAMES.values())
    assert alone.grid == "present" and alone.date.text == "2026-01-02 03:04"
    assert interpret.merge(interpret.load_backup_dir(reads), alone).warnings == []


def test_a_stage_that_is_off_is_skipped(calibrated, tmp_path):
    def off(data):
        data[enc.MATRIX_FLAG] = 0
        data[slots.FLAG_COUNT] -= 1

    slot = interpret.load_eeprom(changed(calibrated[1], tmp_path / "e", "cal_slot1", off), SLOT)
    assert slot.enabled("matrix") is False
    drive = interpret.response(slot.sections, np.array([[1.0], [0], [0]]), slot.enabled)
    assert drive[1, 0] == pytest.approx(0, abs=1e-3)


def test_an_erased_slot(calibrated, tmp_path):
    def erase(data):
        data[:15] = bytes(15)

    slot = interpret.load_eeprom(changed(calibrated[1], tmp_path / "e", "cal_slot1", erase), SLOT)
    assert "empty or erased" in interpret.analyse(slot, PANEL).verdict


@pytest.mark.parametrize("body, text", [
    ("f1 40 01 02 02 01 1a 03 04", "2026-01-02 03:04"),
    ("f1 40 01 02 00 00 00 00 00", "none"),
    ("f1 40 01 02 ff ff ff ff ff", "not a date"),
    ("", "unreadable"),
])
def test_date_reply(body, text):
    assert interpret.date_from_reply(bytes.fromhex(body)).text.startswith(text)


def test_the_panel_from_an_edid(tmp_path):
    edid = bytearray(128)
    edid[:8] = bytes([0, 255, 255, 255, 255, 255, 255, 0])
    edid[23] = 120
    for i, value in enumerate(round(v * 1024) for v in (0.64, 0.33, 0.30, 0.60, 0.15, 0.06, 0.3127, 0.329)):
        edid[27 + i] = value >> 2
        edid[25 + i // 4] |= (value & 3) << (6 - 2 * (i % 4))
    (tmp_path / "edid.bin").write_bytes(edid)
    panel = interpret.panel_from_edid(tmp_path / "edid.bin")
    assert panel.primaries[1] == pytest.approx((0.30, 0.60), abs=0.001)
    assert panel.gamma == 2.2 and "not a measurement" in panel.source
    (tmp_path / "bad.bin").write_bytes(bytes(128))
    with pytest.raises(Refused):
        interpret.panel_from_edid(tmp_path / "bad.bin")


def test_the_command(calibrated, tmp_path, capsys):
    reads, eeprom = calibrated
    panel = ["--primaries", "0.674,0.318", "0.210,0.705", "0.149,0.056", "--white", "0.303,0.319"]
    argv = ["inspect", "--backup", str(reads), *panel, "--csv", str(tmp_path / "csv"), "--plot", str(tmp_path / "p.svg")]
    assert cli.main(argv) == 0
    assert "VERDICT" in capsys.readouterr().out
    assert len((tmp_path / "csv/final.csv").read_text().splitlines()) == 1025
    ElementTree.parse(tmp_path / "p.svg")
    assert cli.main(["inspect", "--eeprom-backup", str(eeprom), "--slot", "2", *panel]) == 0
    assert cli.main(["inspect", "--backup", str(reads), "--eeprom-backup", str(eeprom), *panel]) == 0
    assert cli.main(["inspect", "--backup", str(reads)]) == 1, "the panel is not guessed"
    (reads.parent / "bad").mkdir(exist_ok=True)
    (reads.parent / "bad" / "manifest.json").write_text("{}")
    assert cli.main(["inspect", "--backup", str(reads.parent / "bad"), *panel]) == 1
