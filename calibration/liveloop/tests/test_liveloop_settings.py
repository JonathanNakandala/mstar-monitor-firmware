"""The Custom menu's settings over the live build's channel (firmware/livecal/settings.c, built for this machine), and what the
Mac's side does with them (calibration/liveloop/settings.py, series.py). Nothing is opened or sent."""

import ctypes

import pytest
from liveloop import __main__ as cli
from liveloop import fake, series
from liveloop.link import MODES, Link, Stop, ctl
from liveloop.loop import Log
from liveloop.settings import GET, ROWS, SET, Panel
from liveloop_support import entries, link_to


@pytest.fixture
def monitor(lib):
    return fake.Monitor(lib).arm()


STOCK = {name: "lively" if name == "look" else values[0] for name, values in ROWS.items()}


def state(monitor) -> list[bytes]:
    lib = monitor.lib
    sizes = {"t_reg": 65536, "backlight": 12, "t_mode": 4, "t_choice": 4, "t_look": 4, "live_stages": 4, "live_loads": 4,
             "live_applied": 4, "t_changed": 4, "t_repaint": 4}
    return [bytes((ctypes.c_uint8 * n).in_dll(lib, name)) for name, n in sizes.items()]


def test_every_value_of_every_row_is_set_read_back_and_shown(monitor):
    menu = Panel(link_to(monitor))
    for name, values in ROWS.items():
        for value in (*values, *reversed(values)):
            if (name, value) == ("hdr", "pleasing"):
                continue
            shown = monitor.number("t_repaint").value
            before = menu.get().chosen
            after = menu.set(name, value)
            assert after.chosen == before | {name: value}, "and nothing else"
            assert monitor.number("t_repaint").value == shown + (before[name] != value), "the menu is painted again"


def test_a_mode_that_would_make_stock_save_is_refused(monitor):
    menu = Panel(link_to(monitor))
    with pytest.raises(Stop, match="choose pleasing once in the menu"):
        menu.set("hdr", "pleasing")
    assert menu.get().chosen["hdr"] == "reference"
    monitor.number("t_vivid").value = 1
    menu.set("hdr", "stock")
    assert menu.set("hdr", "pleasing").tone == "roll-off"
    with pytest.raises(Stop, match="Smart HDR Normal"):
        menu.set("hdr", "reference")


def test_what_is_wrong_changes_nothing_and_is_answered_with_an_error(monitor):
    menu = Panel(link_to(monitor))
    menu.set("dimming", "on")
    before = state(monitor)
    for args, error in [((SET, 7, 0), 3), ((SET, 255, 0), 3), ((SET, 0, 5), 3), ((SET, 1, 3), 3), ((SET, 4, 255), 3), ((GET, 5), 3),
                        ((SET,), 2), ((SET, 4), 2), ((SET, 4, 2, 0), 2), ((GET,), 2), ((GET, 0, 0), 2), ((14, 0, 0), 7), ((255,), 7)]:
        reply = monitor.raw(bytes([ctl.OPCODE, *args]))
        assert (len(reply), reply[1]) == (16, error), args
        assert state(monitor) == before, args
    assert monitor.raw(bytes([ctl.OPCODE, SET, 4, 2]), damage=1)[1] == 2, "checksum"
    assert state(monitor) == before
    with pytest.raises(Stop, match="the settings are"):
        menu.set("dimming", "off")


def test_reading_changes_nothing(monitor):
    menu = Panel(link_to(monitor))
    before = state(monitor)
    for _ in range(3):
        menu.get(), menu.identity(), menu.link.status()
    assert state(monitor) == before


def test_not_armed_or_timed_out_nothing_is_taken(lib):
    monitor = fake.Monitor(lib)
    message = bytes([ctl.OPCODE, SET, 4, 2])
    assert monitor.raw(message) == b""
    monitor.arm()
    assert monitor.raw(message)[1] == 0
    monitor.later(1_800_000)
    assert monitor.raw(bytes([ctl.OPCODE, SET, 4, 0])) == b""
    assert monitor.arm().raw(bytes([ctl.OPCODE, GET, 0]))[7] == 2, "the row keeps its value, as the menu shows it"


def test_the_last_one_counts_menu_or_message(monitor):
    menu = Panel(link_to(monitor))
    menu.set("dimming", "on")
    monitor.row(0, 2)
    now = menu.get()
    assert (now.chosen["dimming"], now.uniform, now.zones_full) == ("uniform", True, True)
    assert not menu.set("dimming", "on").uniform


def test_a_zone_step_that_does_not_reach_us_shows(monitor):
    """Auto with Reference must be uniform. If the monitor says so and its last zone step did not do it, that is the fault."""
    monitor.number("t_stuck").value = 1
    now = Panel(link_to(monitor)).get()
    assert (now.chosen["dimming"], now.uniform, now.zones_full) == ("auto", True, False)
    assert "uniform; last zone step by the picture" in now.text()


def test_driving_puts_everything_back(monitor, tmp_path):
    menu, log = Panel(link_to(monitor)), Log(tmp_path / "log.jsonl")
    start = {"hdr": "zoned", "tone": "clip", "hlg": "on", "look": "vivid", "dimming": "uniform", "response": "fast",
             "highlights": "stock"}
    assert menu.apply(start).chosen == start
    with menu.driven(log, cli.driven_to("reference")) as now:
        assert now.chosen == start | cli.driven_to("reference")
        menu.link.switch(15)
    assert menu.get().chosen == start and not menu.get().switches
    with pytest.raises(ZeroDivisionError), menu.driven(log, {"hdr": "stock"}):
        raise ZeroDivisionError
    assert menu.get().chosen == start
    log.close()
    assert [e["where"] for e in entries(tmp_path, "settings")] == ["before", "put back"] * 2


def test_a_setting_whose_answer_was_lost_is_still_checked(monitor):
    lost = []

    def drop_one(message):
        if message[1] == SET and not lost:
            lost.append(monitor.raw(message))
            raise TimeoutError

    monitor.before = drop_one
    assert Panel(link_to(monitor)).set("dimming", "uniform").chosen["dimming"] == "uniform"


# ---- the first series and the commands


@pytest.fixture
def command(monkeypatch):
    monkeypatch.setattr(cli.Link, "__init__", lambda self, t, sleep=None, _i=Link.__init__: _i(self, t, lambda s: None))

    def run(monitor, *argv, meter=None):
        meter = meter or fake.Meter(monitor)
        return cli.main([*argv, "--execute"], lambda: monitor, lambda ccss: (meter, meter.close), lambda q: cli.CONFIRM)

    return run


@pytest.mark.parametrize("name", ["first", "compare", "loop"])
def test_a_series_needs_no_hand_at_the_menu_and_leaves_it_as_it_was(monitor, command, tmp_path, name):
    Panel(link_to(monitor)).apply({"hdr": "stock", "dimming": "on"})
    out = tmp_path / "out"
    assert command(monitor, name, "--ccss", "x", "--out", str(out)) in (0, 3)  # 3: the loop's limits not met
    now = Panel(link_to(monitor)).get()
    assert now.chosen == STOCK | {"dimming": "on"} and not now.switches
    rows = entries_of(out / ("readings.jsonl" if name == "loop" else f"{name}.jsonl"))
    notes = [r for r in rows if r["kind"] == "settings"]
    assert notes[0]["where"] == "before" and notes[-1]["where"] == "put back" and len(notes) >= 5
    assert all(n["uniform"] and n["on_screen"] == "reference" for n in notes[1:-1])


def entries_of(path):
    import json

    return [json.loads(line) for line in path.read_text().splitlines()]


def test_the_first_series_prints_the_predictions_beside_the_readings(monitor, command, tmp_path, capsys):
    assert command(monitor, "first", "--matched", "--ccss", "x", "--out", str(tmp_path / "out")) == 0
    text = capsys.readouterr().out
    print(text)
    assert text.count("model O") == 4 and text.count("model N") == 3 and text.count("read  ") == 4
    assert [text.index(f"{case}: {series.EXPECTED[case]}") for case in ("none", "six", "curve", "matched")] == sorted(
        text.index(f"{case}: ") for case in ("none", "six", "curve", "matched"))
    assert series.added(series.MODEL_O["none"]) == pytest.approx(1.64, abs=0.01)


def test_a_meter_that_dies_leaves_the_menu_as_it_was(monitor, command, tmp_path):
    meter = fake.Meter(monitor)
    meter.then = lambda n: (_ for _ in ()).throw(RuntimeError("no light")) if n > 9 else None
    Panel(link_to(monitor)).set("hdr", "zoned")
    assert command(monitor, "first", "--ccss", "x", "--out", str(tmp_path / "out"), meter=meter) == 1
    now = Panel(link_to(monitor)).get()
    assert now.chosen["hdr"] == "zoned" and not now.switches


def test_list_set_and_stock(monitor, command, capsys):
    assert command(monitor, "set", "dimming", "uniform") == 0 and command(monitor, "settings") == 0
    out = capsys.readouterr().out
    assert "copy='A'" in out and "dimming     uniform" in out
    assert command(monitor, "set", "tone", "nonsense") == 1
    assert command(monitor, "stock") == 0
    assert Panel(link_to(monitor)).get().chosen == STOCK
    assert MODES[monitor.number("t_mode").value] == "stock"
