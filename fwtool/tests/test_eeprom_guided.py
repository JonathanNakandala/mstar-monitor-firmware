"""`fwtool backup eeprom` and `fwtool restore eeprom` from the command line down, against a made-up monitor: factory mode
ends on every way out, and the restore needs its override, its sentence and a backup of this same monitor."""

import itertools
import json
import os

import pytest
from fwtool import private
from fwtool.eeprom import cli, regions, stored
from test_eeprom_backup import FAST, FakeMonitor

OVERRIDE = "--i-accept-untested-eeprom-restore"


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setenv(private.ENV, str(tmp_path / "private"))
    count = itertools.count()
    monkeypatch.setattr(cli, "_stamp", lambda: f"20260101T{next(count):06}Z")
    return private.of("desk")


def types(prompt):
    """A user who types what is asked."""
    if cli.PHRASE in prompt:
        return cli.PHRASE
    if "exactly" in prompt:
        return prompt.strip().splitlines()[-1]
    return prompt.split("Type ")[1].split(" to continue")[0]


def take(dev, *extra, ask=types):
    return cli.backup(["--unit", "desk", *extra], open_device=lambda: dev, ask=ask, config=FAST)


def put(dev, source, *extra, ask=types):
    return cli.put_back(["--unit", "desk", "--from", str(source), *extra], open_device=lambda: dev, ask=ask, config=FAST)


def backups(place):
    return sorted(p for p in place.kind("eeprom").iterdir() if "restore" not in p.name)


def contrast(dev, value):
    dev.eeprom[0x1F1B : 0x1F1B + 16] = bytes([value] * 16)


@pytest.fixture
def saved(place):
    dev = FakeMonitor(factory_mode=False)
    assert take(dev) == 0
    (out,) = backups(place)
    return dev, out


# -- the backup ----------------------------------------------------------------------------------------


def test_the_backup_is_complete_private_and_leaves_factory_mode(saved, place, capsys):
    dev, out = saved
    assert stored.problems(out) == [] and not dev.factory_mode and not dev.writes
    assert json.loads((out / "manifest.json").read_text())["label"] == "desk"
    assert not (place.kind("settings") / cli.ON).exists()
    if os.name == "posix":
        assert all(p.stat().st_mode & 0o077 == 0 for p in [out, *out.iterdir()])
    assert dev.payloads.count(b"\xc0\x11\x03") == 1


def test_it_says_what_changes_before_it_starts_and_what_to_put_back(place, capsys):
    dev = FakeMonitor(factory_mode=False)
    shown = []

    def ask(prompt):
        assert dev.payloads == [], "something was sent before the user agreed"
        shown.append(capsys.readouterr().out)
        return types(prompt)

    assert take(dev, ask=ask) == 0
    for name in ("FACTORY MODE", "Smart HDR", "Uniformity", "Auto Select", "NOT in the backup"):
        assert name in shown[0]
    after = capsys.readouterr().out
    assert after.index("Factory mode is off") < after.index("PUT BACK BY HAND") and "Auto Select" in after


def test_without_the_phrase_nothing_is_sent(place):
    dev = FakeMonitor(factory_mode=False)
    assert take(dev, ask=lambda _p: "yes") == 1 and dev.payloads == []


def test_without_a_terminal_nothing_is_sent(place, monkeypatch):
    dev = FakeMonitor(factory_mode=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert take(dev, ask=cli._terminal) == 1 and dev.payloads == []


@pytest.mark.parametrize("error", [KeyboardInterrupt, OSError, TimeoutError, ValueError])
def test_factory_mode_ends_whatever_happens(place, error, capsys):
    dev = FakeMonitor(factory_mode=False)
    real, count = dev._request, itertools.count()

    def request(wire):
        if wire[2:4] == b"\xc0\x09" and next(count) >= 40:
            raise error("cut")
        real(wire)

    dev._request = request
    if error is ValueError:  # a fault of the program is not hidden, but factory mode still ends
        with pytest.raises(ValueError):
            take(dev)
    else:
        assert take(dev) in (1, 130)
    assert not dev.factory_mode and "PUT BACK BY HAND" in capsys.readouterr().out
    assert not (place.kind("settings") / cli.ON).exists()
    assert not any(stored.problems(p) == [] for p in backups(place))


def test_when_it_cannot_be_ended_that_is_said_and_the_next_run_refuses(place, capsys):
    dev = FakeMonitor(factory_mode=False)
    real = dev._request

    def request(wire):
        if wire[2:5] == b"\xc0\x11\x00":
            raise OSError("gone")
        real(wire)

    dev._request = request
    assert take(dev) != 0 and "FACTORY MODE MAY STILL BE ON" in capsys.readouterr().out
    assert (place.kind("settings") / cli.ON).exists()
    dev._request, sent = real, len(dev.payloads)
    assert take(dev) == 1 and len(dev.payloads) == sent, "refused before anything was sent"
    assert take(dev, "--factory-mode-off") == 0
    assert not dev.factory_mode and not (place.kind("settings") / cli.ON).exists()
    assert take(dev) == 0


def test_a_setting_that_cannot_be_noted_stops_it_before_factory_mode(place):
    dev = FakeMonitor(factory_mode=False)
    real = dev._request

    def request(wire):
        real(wire)
        if wire[2:4] == b"\x01\xea":
            dev.pending = b""

    dev._request = request
    assert take(dev) == 1 and b"\xc0\x11\x03" not in dev.payloads


# -- the restore, which was never tried on a monitor -----------------------------------------------------


def test_the_dry_run_warns_and_opens_nothing(saved, capsys):
    _, out = saved

    def never():
        raise AssertionError("opened")

    assert cli.put_back(["--unit", "desk", "--from", str(out)], open_device=never, ask=None, config=FAST) == 0
    text = capsys.readouterr().out
    assert "NEVER BEEN TRIED" in text and "FACTORY CALIBRATION" in text and "Dry run" in text
    assert "settings_contrast" in text and "factory_grid" not in text


def test_a_real_run_needs_the_override_and_nothing_stands_in_for_it(saved, monkeypatch, capsys):
    dev, out = saved
    sent = len(dev.payloads)
    monkeypatch.setenv("I_ACCEPT_UNTESTED_EEPROM_RESTORE", "1")
    monkeypatch.setenv("FWTOOL_ACCEPT", "1")
    assert put(dev, out, "--write") == 1 and OVERRIDE in capsys.readouterr().err
    assert len(dev.payloads) == sent
    for short in ("--i-accept", "--i"):  # no abbreviation
        with pytest.raises(SystemExit):
            put(dev, out, "--write", short)


def test_a_real_run_needs_the_sentence_at_a_terminal(saved, monkeypatch):
    dev, out = saved
    sent = len(dev.payloads)
    assert put(dev, out, "--write", OVERRIDE, ask=lambda _p: "yes") == 1
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert put(dev, out, "--write", OVERRIDE, ask=cli._terminal) == 1
    assert len(dev.payloads) == sent


def test_contrast_alone_is_written_after_a_fresh_backup(saved, place, capsys):
    dev, out = saved
    contrast(dev, 20)
    dev.eeprom[0x1CEB + 3] ^= 1  # another area differs too: not touched
    before = bytes(dev.eeprom)
    assert put(dev, out, "--write", OVERRIDE) == 0
    assert dev.eeprom[0x1F1B : 0x1F1B + 16] == bytes([75] * 16)
    assert all(0x1F1B <= at < 0x1F2B for at, _ in dev.writes)
    changed = [i for i, (a, b) in enumerate(zip(before, dev.eeprom)) if a != b]
    assert changed and min(changed) >= 0x1F1B and max(changed) < 0x1F2B
    fresh = backups(place)[-1]
    assert fresh != out and stored.problems(fresh) == []
    assert (fresh / "settings_contrast.bin").read_bytes() == bytes([20] * 16)
    text = capsys.readouterr().out
    assert "STILL ON, on purpose" in text and dev.factory_mode
    assert take(dev, "--factory-mode-off") == 0 and not dev.factory_mode


def test_a_backup_of_another_label_or_an_incomplete_one_is_refused(saved):
    dev, out = saved
    sent = len(dev.payloads)
    path = out / "manifest.json"
    doc = json.loads(path.read_text())
    for change in ({"label": "other"}, {"label": None}, {"complete": False}):
        path.write_text(json.dumps(doc | change))
        assert put(dev, out, "--write", OVERRIDE) == 1
    path.write_text(json.dumps(doc))
    (out / "factory_grid.bin").write_bytes(bytes(0x67AC))
    assert put(dev, out, "--write", OVERRIDE) == 1
    assert len(dev.payloads) == sent


def test_another_monitor_with_the_same_label_is_refused(saved):
    _, out = saved
    other = FakeMonitor(factory_mode=False)
    for start, end in ((0x0C11, 0x0C31), (0x1F5B, 0x8707), (0x8707, 0x9691)):
        for i in range(start, end):
            other.eeprom[i] ^= 0x55
    contrast(other, 20)
    assert put(other, out, "--write", OVERRIDE) == 1 and other.writes == [] and not other.factory_mode


def test_areas_the_backup_leaves_out_or_that_are_backup_only_cannot_be_named(saved):
    dev, out = saved
    for name in ("loader_record", "manager_record", "unidentified_9691", "service", "all"):
        with pytest.raises(SystemExit):
            put(dev, out, "--region", name)
    assert set(cli.RESTORABLE) == {r.name for r in regions.REGIONS if r.restorable}


def test_the_first_difference_stops_it_and_the_state_is_said(saved, capsys):
    dev, out = saved
    contrast(dev, 20)
    dev.eeprom[0x1CEB + 0x20] ^= 1  # settings_picture
    dev.eeprom[0x5000] ^= 1  # factory_grid
    dev.stuck_at = 0x1CEB + 0x20
    chosen = ["--region", "factory_grid", "--region", "settings_picture", "--region", "settings_contrast"]
    assert put(dev, out, "--write", OVERRIDE, *chosen) == 1
    assert [at for at, _ in dev.writes] == [0x1F1B, 0x1CEB + 0x20], "contrast first, then stop"
    text = capsys.readouterr().out
    assert "written and read back      settings_contrast" in text and "PARTLY written, or wrong   settings_picture" in text
    assert "not touched                factory_grid" in text and "Do NOT take the power away" in text
    assert dev.factory_mode, "needed to go on"
    sent = len(dev.payloads)
    assert put(dev, out, "--write", OVERRIDE, *chosen) == 1 and len(dev.payloads) == sent
    dev.stuck_at = None
    assert put(dev, out, "--write", OVERRIDE, "--continue", *chosen) == 0
    assert stored.load(out).data("factory_grid") == bytes(dev.eeprom[0x1F5B : 0x1F5B + 0x67AC])


def test_not_one_byte_more_is_written_after_a_wrong_read_back(saved):
    dev, out = saved
    for at in (0x5000, 0x6000, 0x7000):
        dev.eeprom[at] ^= 1
    dev.stuck_at = 0x5000
    assert put(dev, out, "--write", OVERRIDE, "--region", "factory_grid") == 1
    assert [at for at, _ in dev.writes] == [0x5000]


def test_nothing_to_write_ends_factory_mode_again(saved, capsys):
    dev, out = saved
    assert put(dev, out, "--write", OVERRIDE) == 0
    assert dev.writes == [] and not dev.factory_mode and "Nothing was written" in capsys.readouterr().out


def test_continue_needs_something_to_continue(saved):
    dev, out = saved
    sent = len(dev.payloads)
    assert put(dev, out, "--write", OVERRIDE, "--continue") == 1 and len(dev.payloads) == sent
