"""The loop looks at the Mac's HDR switch and brightness slider before anything is opened. The display here is made up."""

import pytest
from liveloop import __main__ as cli
from liveloop import mac
from liveloop.link import Stop

GOOD = {"hdr": True, "brightness": 0.83}
COMMANDS = {
    "loop": ["loop"], "compare": ["compare"], "first": ["first"], "table check": ["table", "check", "table.npz"],
}


def attempt(command, state, tmp_path, *more):
    opened = []

    class Opened(Exception):
        pass

    def transport():
        opened.append("monitor")
        raise Opened

    argv = [*COMMANDS[command], "--ccss", "x.ccss", "--out", str(tmp_path / "out"), "--execute", *more]
    try:
        code = cli.main(argv, transport, None, lambda q: cli.CONFIRM, display=lambda: state)
    except Opened:
        code = "opened"
    return code, opened


@pytest.mark.parametrize("command", COMMANDS)
def test_a_wrong_display_stops_every_measuring_command_before_the_monitor_is_opened(command, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mac.sys, "platform", "darwin")
    for state, words in (({"hdr": False, "brightness": None}, "HDR is off"), ({"hdr": True, "brightness": 0.5}, "slider"),
                         ({"hdr": True, "brightness": None}, "no brightness")):
        assert attempt(command, state, tmp_path) == (1, [])
        out = capsys.readouterr().out
        assert "STOPPED" in out and words in out
    assert not (tmp_path / "out").exists()
    assert attempt(command, GOOD, tmp_path) == ("opened", ["monitor"])


def test_another_factor_needs_its_slider(capsys):
    with pytest.raises(Stop, match="--slider"):
        mac.check(1.83, None, lambda: GOOD, "darwin")
    mac.check(1.83, 0.807, lambda: {"hdr": True, "brightness": 0.8069}, "darwin")
    with pytest.raises(Stop, match="0.830"):
        mac.check(1.83, 0.807, lambda: GOOD, "darwin")


def test_a_failing_question_stops_too():
    def fails():
        raise RuntimeError("expected one Dell display, found 0")

    with pytest.raises(Stop, match="found 0"):
        mac.check(2.01, None, fails, "darwin")


def test_elsewhere_it_says_that_nothing_was_checked(capsys):
    mac.check(2.01, None, None, "linux")
    assert "NOT checked" in capsys.readouterr().out


def test_the_real_monitor_is_never_used_without_the_check(tmp_path, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(mac, "read_status", lambda: asked.append(1) or {"hdr": False})
    monkeypatch.setattr(mac.sys, "platform", "darwin")
    argv = ["loop", "--ccss", "x", "--out", str(tmp_path / "out"), "--execute"]
    assert cli.main(argv, ask=lambda q: cli.CONFIRM) == 1
    assert asked == [1]
