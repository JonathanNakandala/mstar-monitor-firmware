"""The commands: dry runs, what each needs, and a whole run against the simulated monitor."""

import io
import json
import stat

import pytest
from fwtool import private
from sdr import __main__ as cli
from sdr import encode as enc
from sdr.monitor import Monitor
from sdr.sim import SimMeter, SimMonitor, made_up_record, write_eeprom_backup
from sdr_support import UNIT, Person

SLOT = 1


class Bench:
    """The command line with the simulated monitor in place of the real one."""

    def __init__(self, path, monkeypatch):
        self.sim = SimMonitor()
        self.sim.slots[SLOT] = made_up_record()
        self.original, self.opened = bytes(self.sim.slots[SLOT]), 0
        self.eeprom = write_eeprom_backup(path / "eeprom", self.sim, UNIT)
        self.person = Person(self.sim)
        monkeypatch.setattr(cli, "HidTransport", self.open)
        monkeypatch.setattr(cli, "Monitor", lambda t, **options: Monitor(t, delay=0, **options))
        monkeypatch.setattr(cli, "meter_of", lambda args: SimMeter(self.sim))

    def open(self):
        self.opened += 1
        return self.sim

    def run(self, command, *more, unit=UNIT) -> int:
        return cli.main([command, "--slot", str(SLOT), "--unit", unit, "--execute", *map(str, more)], ask=self.person)

    def backup(self):
        assert self.run("backup", "--eeprom-backup", self.eeprom) == 0
        return max(private.of(UNIT).kind("settings").glob("*-cal1"))


@pytest.fixture
def bench(tmp_path, monkeypatch):
    return Bench(tmp_path, monkeypatch)


@pytest.mark.parametrize("argv", [
    ["status"], ["meter-test"], ["backup", "--slot", "2"], ["verify"], ["discard", "--slot", "1"],
    ["calibrate", "--slot", "2", "--backup", "x"],
    ["calibrate", "--slot", "2", "--backup", "x", "--eeprom-backup", "e", "--write", "--save"],
    ["restore", "--slot", "1", "--eeprom-backup", "e", "--write", "--save"],
])
def test_a_dry_run_is_the_default(argv, bench, monkeypatch, capsys):
    monkeypatch.setattr(cli, "meter_of", lambda args: pytest.fail("opened the meter"))
    assert cli.main(argv, ask=lambda _: pytest.fail("asked")) == 0
    assert "DRY RUN" in capsys.readouterr().out and bench.opened == 0


@pytest.mark.parametrize(("argv", "said"), [
    (["calibrate", "--backup", "x", "--no-correction"], "--write"),
    (["calibrate", "--backup", "x", "--no-correction", "--write", "--save"], "--eeprom-backup"),
    (["calibrate", "--backup", "x", "--write"], "--ccss"),
    (["restore", "--write", "--save"], "--eeprom-backup"),
    (["restore", "--eeprom-backup", "e", "--save"], "--write"),
    (["restore", "--eeprom-backup", "e", "--write"], "--save"),
    (["backup", "--eeprom-backup", "e", "--save"], "--save is for"),
])
def test_what_is_missing_is_named_and_nothing_is_opened(argv, said, bench, capsys):
    assert bench.run(argv[0], *argv[1:]) == 2
    assert said in capsys.readouterr().out and bench.opened == 0


def test_a_monitor_needs_a_label(bench, capsys):
    assert cli.main(["discard", "--slot", "1", "--execute"]) == 2 and "--unit" in capsys.readouterr().out
    assert bench.run("discard", unit="sn-1234567") == 1 and bench.opened == 0


def test_a_whole_run(bench, capsys):
    saved = bench.backup()
    assert stat.S_IMODE((saved / "record.bin").stat().st_mode) == 0o600
    common = ("--backup", saved, "--no-correction", "--write", "--keep-brightness")
    assert bench.run("calibrate", *common) == 0
    assert bench.sim.saves == 0 and "Nothing was saved" in capsys.readouterr().out
    assert bench.run("discard") == 0 and bytes(bench.sim.staging) == bench.original
    assert bench.run("calibrate", *common, "--eeprom-backup", bench.eeprom, "--save") == 0
    assert bench.sim.saves == 1 and bytes(bench.sim.slots[SLOT]) != bench.original
    assert any(json.loads(p.read_text())["saved"] for p in saved.glob("result-*.json"))
    assert bench.run("restore", "--eeprom-backup", bench.eeprom, "--write", "--save") == 0
    assert bytes(bench.sim.slots[SLOT]) == bench.original
    set_vcp = {p for p in bench.sim.sent if p[0] == 0x03}
    assert set_vcp == {b"\x03\xf0\x00\x05", b"\x03\xf0\x00\x06"}, "nothing is set but the CAL preset"


def test_with_osd_the_person_selects_the_slot(bench):
    assert bench.run("backup", "--osd", "--eeprom-backup", bench.eeprom) == 0
    assert not any(p[0] == 0x03 for p in bench.sim.sent)
    assert any("Color Space > CAL1" in p for p in bench.person.prompts)


def test_files_are_checked_before_the_monitor_is_opened(bench, tmp_path, capsys):
    saved, opened = bench.backup(), bench.opened
    other = write_eeprom_backup(tmp_path / "other", SimMonitor(), "other")
    common = ("--backup", saved, "--no-correction", "--write", "--save")
    assert bench.run("calibrate", *common, "--eeprom-backup", other) == 1
    assert bench.run("restore", "--write", "--save", "--eeprom-backup", other) == 1
    assert "'other'" in capsys.readouterr().out
    empty = write_eeprom_backup(tmp_path / "empty", SimMonitor(), UNIT)
    assert bench.run("calibrate", *common, "--eeprom-backup", empty) == 1
    assert bench.run("restore", "--write", "--save", "--eeprom-backup", empty) == 1
    assert bench.opened == opened


def test_an_unfinished_flash_write_or_factory_mode_stops_everything(bench, capsys):
    folder = private.of(UNIT)
    marker = folder.create("settings") / cli.FACTORY_MODE_MARKER
    marker.write_text("{}")
    assert bench.run("discard") == 1 and "factory mode" in capsys.readouterr().out
    marker.unlink()
    session = folder.create("sessions") / "one"
    session.mkdir()
    (session / "journal.json").write_text("not a journal")
    assert bench.run("discard") == 1 and "unfinished" in capsys.readouterr().out
    assert bench.opened == 0


def test_a_script_cannot_confirm(bench, monkeypatch):
    bench.person = cli.typed
    monkeypatch.setattr("sys.stdin", io.StringIO("WRITE CAL1\nSAVE CAL1\n"))
    assert bench.run("restore", "--eeprom-backup", bench.eeprom, "--write", "--save") == 1
    assert bench.sim.saves == 0 and not any(p[0] == 0xF0 for p in bench.sim.sent)


def test_status_reads_only(bench, capsys):
    assert cli.main(["status", "--execute"]) == 0
    assert all(p[0] in (0x01, 0xF1) for p in bench.sim.sent)
    assert "firmware: 0x2902" in capsys.readouterr().out


def test_simulate(capsys):
    assert cli.main(["simulate"]) == 0
    out = capsys.readouterr().out
    assert "CAL1 saved" in out and "every byte as before" in out


def test_save_is_the_only_message_that_reaches_the_settings_memory(bench):
    saved = bench.backup()
    assert bench.run("calibrate", "--backup", saved, "--no-correction", "--write", "--eeprom-backup", bench.eeprom, "--save") == 0
    assert bench.sim.sent.count(enc.SAVE_FRAME) == bench.sim.saves == 1
