"""After refusing another monitor or an unreviewed menu, fwtool says how to go on; it never writes. Files only."""

import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fwtool import advice, cli, flasher, identity, ladder, layout
from test_family_gate import hp_shaped, samsung_shaped, unknown_unsigned
from test_fwtool import BASE, RESOURCE


@pytest.fixture(autouse=True)
def no_device(monkeypatch):
    def opened(*_args):
        raise AssertionError("a device was opened")

    monkeypatch.setattr(cli, "_device", opened)


def flash(tmp_path: Path, base: bytes, target: bytes, *options: str) -> int:
    (tmp_path / "base.bin").write_bytes(base)
    (tmp_path / "target.bin").write_bytes(target)
    return cli.main(["flash", "--base", str(tmp_path / "base.bin"), "--target", str(tmp_path / "target.bin"), *options])


@pytest.mark.parametrize("write", [False, True])
@pytest.mark.parametrize("make, text, other", [
    (samsung_shaped, advice.OTHER_MONITOR, advice.SIGNED),
    (unknown_unsigned, advice.OTHER_MONITOR, advice.SIGNED),
    (hp_shaped, advice.SIGNED, advice.OTHER_MONITOR),
])
def test_another_monitor_is_refused_with_advice(tmp_path, capsys, make, text, other, write):
    options = ("--write", "--session", str(tmp_path / "s"), "--unit", "x") if write else ()
    assert flash(tmp_path, make(), make(), *options) == 1
    out = capsys.readouterr().out
    assert "monitor check" in out and text in out and other not in out
    assert not (tmp_path / "s").exists()


def test_the_dell_gets_no_advice(tmp_path, capsys):
    assert flash(tmp_path, BASE, RESOURCE) == 0
    assert "only been tested" not in capsys.readouterr().out


def test_a_silent_or_busy_chip_is_a_link_problem_not_another_monitor():
    registry = identity.Registry()
    for jedec, status in ((b"\xff\xff\xff", 0), (b"\0\0\0", 0), (layout.JEDEC_ID, 2)):
        with pytest.raises(identity.IdentityRefused) as e:
            registry.check_chip("dell-up2718q", jedec, status)
        assert not isinstance(e.value, identity.OtherMonitor)
    with pytest.raises(identity.OtherMonitor):
        registry.check_chip("dell-up2718q", bytes.fromhex("ef4018"), 0)


def test_an_unreviewed_menu_is_refused_with_its_digest(tmp_path, capsys, monkeypatch):
    at = layout.CODE_COPIES[0]
    target = bytearray(BASE)
    target[at : at + 0x20] = struct.pack("<8I", *range(1, 9))
    monkeypatch.setattr(ladder, "copy_problem", lambda block, _at: None if block[:4] == b"\1\0\0\0" else "blank")
    monkeypatch.setattr(ladder, "copy_digest", lambda _block: "ab" * 32)
    assert flash(tmp_path, BASE, bytes(target), "--no-programmer") == 1
    assert advice.unreviewed_menu("ab" * 32) in capsys.readouterr().out
    monkeypatch.setattr(ladder, "LINTED_BODIES", frozenset({"ab" * 32}))
    assert ladder.unreviewed_copy(BASE, bytes(target)) is None


def test_the_advice_names_things_that_exist():
    assert (identity.PROFILES_DIR.is_dir() and identity.POLICY_DIR.is_dir() and identity.WRITABLE
            and "mstarfw/src/mstarfw/data/profiles" in advice.OTHER_MONITOR and "data/layout_policy" in advice.OTHER_MONITOR
            and "WRITABLE" in advice.OTHER_MONITOR)
    assert isinstance(ladder.LINTED_BODIES, frozenset) and "LINTED_BODIES in fwtool/ladder.py" in advice.unreviewed_menu("")
    assert flasher.Config().family == "dell-up2718q"


def test_a_missing_file_does_not_sound_like_a_half_written_chip(tmp_path, capfd):
    from fwtool import cli
    gone = str(tmp_path / "gone.bin")
    assert cli.main(["flash", "--base", gone, "--target", gone]) == 1
    said = "".join(capfd.readouterr())
    assert "a file was not found" in said and "Do NOT" not in said


def test_a_missing_file_during_a_write_keeps_the_warning(monkeypatch, capfd):
    from fwtool import cli

    def missing(*_args):
        raise FileNotFoundError("gone")
    monkeypatch.setattr(cli, "_run", missing)
    for argv in (["flash", "--write"], ["resume"], ["restore"]):
        assert cli.main(argv) == 2
        assert "Do NOT" in "".join(capfd.readouterr())
