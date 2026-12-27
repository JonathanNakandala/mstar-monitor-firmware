"""Test switches that are part of the calibration data: format 2, the firmware's C files built for this machine, and the
Mac's side. Nothing is opened or sent."""


import pytest
from liveloop import __main__ as cli
from liveloop import fake
from liveloop.link import DEFAULTS, SWITCHES, Stop, ctl, format2
from liveloop.settings import Panel
from liveloop_support import DEFAULT, entries, link_to, run, shaped

ALL = ("six", "curve", "matched", "strength")


@pytest.fixture
def monitor(lib):
    return fake.Monitor(lib).arm()


def on(block, *names, strength=None, mode="reference"):
    return format2.with_switches(block, mode, names, strength)


def test_a_block_without_switches_is_as_before_and_the_bytes_are_reserved_ones():
    assert DEFAULT[32:64] == bytes(32)
    assert format2.switches_of(DEFAULT, "reference") == ((), 0)
    made = format2.block({"zoned": {"switches": ["six", "curve"]}, "pleasing": {"strength": 40}})
    assert made[32:38] == bytes([0, 0, 3, 0, 8, 40]) and made[38:64] == bytes(26)
    assert format2.switches_of(made, "pleasing") == (("strength",), 40)
    for bad in ({"switches": ["seven"]}, {"strength": 34}, {"strength": 51}):
        with pytest.raises(ValueError):
            format2.block({"reference": bad})


def test_they_are_in_force_after_every_load(monitor):
    link = link_to(monitor)
    link.send(on(shaped(), "six", "curve", "matched", strength=40))
    for _ in range(3):
        status, switches = link.confirm(), link.switches()
        assert status.switches == 15 and status.strength == 40 and switches.now == ALL and not switches.manual
        assert switches.data["reference"] == (ALL, 40) and switches.data["zoned"] == ((), 0)
        monitor.reload()
    Panel(link).set("hdr", "zoned")
    assert not link.status().switches
    Panel(link).set("hdr", "reference")
    assert link.status().switches == 15


def test_by_hand_replaces_them_until_the_next_load(monitor):
    link = link_to(monitor)
    link.send(on(shaped(), "six"))
    for which in (0, SWITCHES["curve"]):
        assert link.switch(which).switches == which
        assert link.switches().manual
        monitor.reload()
        assert link.status().switches == SWITCHES["six"] and not link.switches().manual


@pytest.mark.parametrize(("bits", "strength"), [(16, 0), (8, 0), (8, 34), (8, 51), (1, 40)])
def test_the_monitor_refuses_what_it_does_not_know(monitor, bits, strength):
    link = link_to(monitor)
    link.send(on(shaped(), "six"))
    held = monitor.block()
    bad = shaped()
    bad = format2.seal(bad[:32] + bytes([bits, strength]) + bad[34:])
    link.current = None
    with pytest.raises(Stop, match="refused"):
        link.send(bad)
    assert monitor.block() == held and link.status().switches == SWITCHES["six"]


def test_drop_disarm_and_stock_end_them(monitor):
    link = link_to(monitor)
    block = on(shaped(), "curve")
    for end in (link.drop, lambda: link.order(5), lambda: monitor.later(1_800_001)):
        link.current = None
        monitor.arm() if not monitor.raw(bytes([ctl.OPCODE, 0])) else None
        Panel(link).set("hdr", "reference")
        link.send(block)
        assert link.status().switches == SWITCHES["curve"]
        end()
        assert monitor.number("live_stages").value == 0


def test_the_loop_calibrates_with_them_and_keeps_them_in_the_block(lib, tmp_path):
    base = on(DEFAULT, "six", "matched", strength=44)
    monitor, result = run(lib, tmp_path, base=base)
    assert format2.switches_of(result.best.block, "reference") == (("six", "matched", "strength"), 44)
    assert monitor.number("live_stages").value == 13 and monitor.number("live_strength").value == 44
    assert all(e["switches"] == ["six", "matched", "strength"] for e in entries(tmp_path, "settings"))


def test_the_commands_show_them(monitor, tmp_path, capsys):
    assert cli.main(["loop", "--switches", "six,curve", "--strength", "40"]) == 0
    assert "switches in the data: six, curve, strength (40)" in capsys.readouterr().out
    path = tmp_path / "block.hdr2"
    path.write_bytes(on(shaped(), "matched"))
    assert cli.main(["send", str(path)]) == 0
    assert "switches in the data: reference matched" in capsys.readouterr().out
    for argv in (["send", str(path)], ["status"], ["settings"]):
        assert cli.main([*argv, "--execute"], lambda: monitor, ask=lambda q: cli.CONFIRM) == 0
        out = capsys.readouterr().out
        assert "switches in the data" in out and "on now             matched (from the data)" in out
    with pytest.raises(SystemExit):
        cli.main(["loop", "--switches", "strength"])
    assert DEFAULTS == 0


def test_the_model_loop_knows_the_switches_in_the_data(lib, tmp_path):
    from liveloop.loop import Log, Loop

    monitor = fake.Monitor(lib, path=fake.made_up_path()).arm()
    log = Log(tmp_path / "log.jsonl")
    base = format2.with_switches(format2.block({}), "reference", ("six",), 35)
    result = Loop(link_to(monitor), fake.Meter(monitor), log, base, check_seed=1).run()
    log.close()
    assert result.final.average < 4.5 and monitor.number("live_strength").value == 35
