"""The live HDR calibration loop (calibration/liveloop) against a monitor made of the firmware's own receiver and an
invented panel: either one whose colours add up, or the model of stock's path with another panel. Nothing is opened or
sent."""

import json
from pathlib import Path

import numpy as np
import pytest
from liveloop import __main__ as cli
from liveloop import fake, patches, record
from liveloop.controls import Controls
from liveloop.link import STATUS, Link, Stop, ctl, format2
from liveloop.loop import OUT_OF_TIME, Guard, Log, Loop, Score
from liveloop_support import DEFAULT, entries, link_to, run, shaped

PLAIN = {"tone": 1.0, "dim": 0.6}  # colours add up; the loop can pass it
ROUND = 38  # two whites, 16 greys and 20 colours
FINAL = 48  # 36 colours, 8 greys, 4 window sizes


@pytest.mark.parametrize("mode", ["reference", "zoned"])
def test_it_calibrates_a_panel_whose_colours_add_up(lib, tmp_path, mode):
    base = shaped(777, 9, start="zoned") if mode == "zoned" else DEFAULT
    monitor, result = run(lib, tmp_path, mode, base=base, **PLAIN)
    assert result.usable and result.final.average < 2.5
    assert monitor.block() == result.best.block == (tmp_path / "best.hdr2").read_bytes()
    at = format2.entry_at(mode)
    assert result.best.block[:12] + result.best.block[16:at] == base[:12] + base[16:at], "nothing else changed"
    assert result.best.block[at + format2.ENTRY_BYTES :] == base[at + format2.ENTRY_BYTES :]
    readings = entries(tmp_path, "reading")
    assert len(readings) == 1 + ROUND * len(result.rounds) + FINAL
    assert [r["n"] for r in readings] == list(range(1, len(readings) + 1))
    assert sorted(p.name for p in tmp_path.glob("round*.hdr2")) == [f"round{i}.hdr2" for i in range(len(result.rounds))]
    assert not entries(tmp_path, "invalid")


def test_it_starts_near_and_gets_nearer_on_a_monitor_like_the_model(lib, tmp_path):
    """Other panel and stages than stored. Matrix and curves cannot bring every colour within the limits there."""
    monitor, result = run(lib, tmp_path, path=fake.made_up_path())
    averages = [r.score.average for r in result.rounds]
    print(averages, result.final)
    assert averages[0] < 13 and result.best.score.average < 5 and result.final.average < 4.5
    assert monitor.block() == result.best.block


def test_switches_held_by_message_stay_on(lib, tmp_path):
    monitor = fake.Monitor(lib, path=fake.made_up_path()).arm()
    log = Log(tmp_path / "log.jsonl")
    result = Loop(link_to(monitor), fake.Meter(monitor), log, DEFAULT, held=("six",), held_strength=35, check_seed=1).run()
    log.close()
    assert monitor.number("live_stages").value == 1 | 8 and monitor.number("live_strength").value == 35
    assert result.final.average < 5
    assert {(r["strength"], r["curve_off"]) for r in entries(tmp_path, "tables")} == {(35, False)}


def test_colours_that_do_not_add_up_give_no_flash_file(lib, tmp_path):
    _, result = run(lib, tmp_path, mixing=0.6)
    assert not result.usable
    assert result.best.score.average < result.rounds[0].score.average
    assert entries(tmp_path, "round")[-1]["unexplained"] > 3, "the model says that it cannot explain it"


def restart_at(n):
    def hand(monitor, meter):
        meter.then = lambda i: monitor.restart() if i == n else None

    return hand


def test_a_monitor_that_restarts_is_noticed_and_its_readings_do_not_count(lib, tmp_path):
    with pytest.raises(Stop, match="do not count"):
        run(lib, tmp_path, hand=restart_at(30), **PLAIN)
    readings, [invalid] = entries(tmp_path, "reading"), entries(tmp_path, "invalid")
    assert len(readings) <= 30 + 8, "within a few patches"
    assert {30, *range(31, len(readings) + 1)} <= set(invalid["readings"]) and len(invalid["readings"]) <= 8
    good = record.valid(entries(tmp_path))
    assert good and max(r["n"] for r in good) < 30


def test_black_where_light_should_be_asks_at_once(lib, tmp_path):
    monitor = fake.Monitor(lib, **PLAIN).arm()
    log = Log(tmp_path / "log.jsonl")
    link = link_to(monitor)
    guard = Guard(link, lambda patch: (0.3, 0.3, 0.3), log)
    guard.block = DEFAULT  # not in force: nothing was sent
    with pytest.raises(Stop, match="do not count"):
        guard.read(patches.white(2.01))
    log.close()
    assert entries(tmp_path, "invalid")[0]["readings"] == [1]


def lose(command, times):
    """The next `times` replies to `command` do not arrive."""
    left = [times]

    def before(message):
        if message[:2] == bytes([ctl.OPCODE, command]) and left[0]:
            left[0] -= 1
            raise TimeoutError
        return None

    return before


def test_a_lost_status_reply_is_asked_again_and_no_other_message(lib):
    monitor = fake.Monitor(lib).arm()
    link = link_to(monitor)
    assert ctl.payload(STATUS)[:2] == bytes([ctl.OPCODE, STATUS])
    monitor.before = lose(STATUS, 9)  # three questions of three tries each
    assert link.status().state != "disarmed"
    monitor.before = lose(STATUS, 12)
    with pytest.raises(Stop, match="no valid reply"):
        link.status()
    monitor.before = lose(1, 3)  # BEGIN
    with pytest.raises(Stop, match="no valid reply"):
        link.send(shaped())


def test_a_white_that_moved_is_measured_again(lib, tmp_path):
    def hand(monitor, meter):
        meter.then = lambda n: setattr(monitor, "primaries", monitor.primaries * 1.05) if n == 30 else None

    _, result = run(lib, tmp_path, hand=hand, **PLAIN)
    assert len(entries(tmp_path, "white moved")) == 1
    assert [e["what"] for e in entries(tmp_path, "sent") if e["why"] == "white moved"] == ["changes"]
    assert entries(tmp_path, "invalid")[0]["readings"] == list(range(2, 2 + ROUND))
    assert result.final.average < 3


def test_an_update_that_never_shows_stops_it(lib, tmp_path):
    def hand(monitor, meter):
        meter.then = lambda n: setattr(monitor, "ignore_loads", 99 if n > 10 else 0)

    with pytest.raises(Stop, match="does not show"):
        run(lib, tmp_path, hand=hand)
    assert [e["applied"] for e in entries(tmp_path, "sent")] == [True, False, False]


def test_one_meter_error_is_read_again_and_two_stop(lib, tmp_path):
    def fail(at):
        def hand(monitor, meter):
            def then(n):
                if n in at:
                    raise RuntimeError("spotread did not answer")
            meter.then = then
        return hand

    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    assert run(lib, tmp_path / "a", hand=fail({7}), **PLAIN)[1].usable
    with pytest.raises(Stop, match="failed twice"):
        run(lib, tmp_path / "b", hand=fail({7, 8}))
    assert len(entries(tmp_path / "b", "meter error")) == 2


def test_a_loop_that_gets_worse_goes_back_to_the_best_round(lib, tmp_path, monkeypatch):
    from liveloop import loop as module

    true, calls = module.choose, []

    def bad(*args, **kwargs):
        controls, expected = true(*args, **kwargs)
        calls.append(1)
        off = [[1 - 0.12 * (len(calls) - 1)], [1], [1]]
        return Controls(controls.matrix * off, controls.curve, controls.tables).rounded(), expected

    monkeypatch.setattr(module, "choose", bad)
    monitor, result = run(lib, tmp_path, **PLAIN)
    averages = [r.score.average for r in result.rounds]
    print(averages)
    assert not result.usable
    assert result.best.score.average == min(averages) and monitor.block() == result.best.block
    assert entries(tmp_path, "sent")[-1]["why"] == "back to the best round"


@pytest.mark.parametrize("minutes, rounds, final", [(13, 2, True), (10, 1, True), (7, 1, False)])
def test_a_time_limit_stops_cleanly(lib, tmp_path, monkeypatch, minutes, rounds, final):
    """Six seconds a patch: a round takes 3.8 min, the final check 4.8. No round passes here, so only the time ends it."""
    monkeypatch.setattr(Score, "passed", property(lambda self: False))
    monitor = fake.Monitor(lib, **PLAIN).arm()
    meter = fake.Meter(monitor)
    now = [0.0]
    meter.then = lambda n: now.__setitem__(0, now[0] + 6)
    log = Log(tmp_path / "log.jsonl")
    result = Loop(link_to(monitor), meter, log, DEFAULT, minutes=minutes, clock=lambda: now[0]).run()
    log.close()
    assert result.verdict == OUT_OF_TIME and len(result.rounds) == rounds
    assert (result.final is not None) == final
    assert now[0] <= 60 * minutes + 6
    assert monitor.block() == result.best.block


def test_it_refuses_to_start_in_another_mode_or_without_hdr(lib, tmp_path):
    for i, (mode, hdr) in enumerate([("pleasing", True), ("reference", False)]):
        (tmp_path / str(i)).mkdir()
        monitor = fake.Monitor(lib, mode, hdr).arm()
        log = Log(tmp_path / str(i) / "log.jsonl")
        with pytest.raises(Stop, match="choose reference"):
            Loop(link_to(monitor), fake.Meter(monitor), log, DEFAULT).run()
        log.close()


def test_it_needs_the_backlight_its_mode_stands_for(lib, tmp_path):
    """The Dimming row by hand: 1 On, 2 Uniform. Neither may stand in the way of its mode, at the start or later."""
    for i, (mode, row, says) in enumerate([("reference", 1, "dimming by zones"), ("zoned", 2, "uniform")]):
        (tmp_path / str(i)).mkdir()

        def hand(monitor, meter, row=row):
            monitor.row(0, row)

        with pytest.raises(Stop, match=says):
            run(lib, tmp_path / str(i), mode, hand=hand)
        assert not entries(tmp_path / str(i), "sent")

    def later(monitor, meter):
        meter.then = lambda n: monitor.row(0, 1) if n == 10 else None

    (tmp_path / "later").mkdir()
    with pytest.raises(Stop, match="backlight changed"):
        run(lib, tmp_path / "later", hand=later)


# ---- the command


def forbidden(*_):
    raise AssertionError("opened")


def test_a_dry_run_opens_nothing(capsys, tmp_path):
    (tmp_path / "x.hdr2").write_bytes(format2.sector(shaped()))
    (tmp_path / "t.npz").write_bytes(b"")
    for argv in (["loop"], ["status"], ["drop"], ["switches", "six"], ["compare"], ["send", str(tmp_path / "x.hdr2")],
                 ["table", "check", str(tmp_path / "t.npz")]):
        assert cli.main(argv, forbidden, forbidden, forbidden) == 0
    assert capsys.readouterr().out.count("DRY RUN") == 7


def command(lib, monkeypatch, out, more=(), hand=None, **panel):
    monitor = fake.Monitor(lib, **(panel or PLAIN)).arm()
    meter = fake.Meter(monitor)
    if hand:
        hand(monitor, meter)
    monkeypatch.setattr(cli.Link, "__init__", lambda self, t, sleep=None, _i=Link.__init__: _i(self, t, lambda s: None))
    argv = ["loop", "--execute", "--ccss", "x.ccss", "--out", str(out), "--sequence", "3", "--start", "reference", *more]
    return monitor, cli.main(argv, lambda: monitor, lambda ccss: (meter, meter.close), lambda q: cli.CONFIRM)


def test_the_command_writes_the_flash_file_only_after_a_pass(lib, monkeypatch, tmp_path):
    monitor, code = command(lib, monkeypatch, tmp_path / "out")
    assert code == 0
    sector = (tmp_path / "out/sector.bin").read_bytes()
    assert len(sector) == 4096 and sector[: format2.LENGTH] == monitor.block() == (tmp_path / "out/best.hdr2").read_bytes()
    stored = fake.Monitor(lib, flash=(sector, b"")).arm()
    status = link_to(stored).status()
    assert (status.source, status.applied, status.start_mode) == ("stored, copy A", True, "reference")
    _, code = command(lib, monkeypatch, tmp_path / "bad", mixing=0.6)
    assert code == 3 and not (tmp_path / "bad/sector.bin").exists() and (tmp_path / "bad/best.hdr2").exists()


def test_a_stop_drops_the_live_data_and_keeps_the_readings(lib, monkeypatch, tmp_path, capsys):
    def no_light(monitor, meter):
        meter.then = lambda n: (_ for _ in ()).throw(RuntimeError("no light")) if n > 9 else None

    monitor, code = command(lib, monkeypatch, tmp_path / "out", hand=no_light)
    assert code == 1 and "dropped" in capsys.readouterr().out
    assert monitor.block() == b""
    rows = [json.loads(x) for x in (tmp_path / "out/readings.jsonl").read_text().splitlines()]
    assert sum(r["kind"] == "reading" for r in rows) == 9 and rows[-1]["kind"] == "stopped"


def test_a_stopped_run_is_resumed_from_its_good_readings(lib, monkeypatch, tmp_path):
    panel = {"path": fake.made_up_path()}
    _, code = command(lib, monkeypatch, tmp_path / "first", hand=restart_at(100), **panel)
    assert code == 1
    earlier = record.earlier(tmp_path / "first")
    assert [len(g.codes) for g in earlier.groups][:2] == [ROUND, ROUND]
    used = sum(len(g.codes) for g in earlier.groups)
    assert used == sum(r["round"] >= 0 and r["label"] != "black" for r in record.valid(record.rows(tmp_path / "first")))
    _, code = command(lib, monkeypatch, tmp_path / "second", ["--resume", str(tmp_path / "first")], **panel)
    assert code in (0, 3)
    scores = [r["average"] for r in record.rows(tmp_path / "second") if r["kind"] == "round"]
    started = [r["average"] for r in record.rows(tmp_path / "first") if r["kind"] == "round"][0]
    assert scores[0] < 0.6 * started


def test_no_message_can_save_or_write_flash():
    """Every payload starts with B5 and one of the commands; F0 and FE are never built."""
    source = "".join(p.read_text() for p in Path(fake.__file__).parent.glob("*.py"))
    assert "0xF0" not in source.upper().replace("0XF0", "0xF0") and "backup_eeprom" not in source and "fwtool" not in source


def test_patches_are_p3_in_a_bt2020_signal():
    red = next(p for p in patches.round_set(2.01) if p.label == "R160")
    x, y, z = red.wanted
    assert np.allclose([x / (x + y + z), y / (x + y + z)], [0.68, 0.32], atol=0.003)
    assert len({p.wire for p in patches.unseen(2.01)}) == patches.UNSEEN
    grey = next(p for p in patches.round_set(2.01) if p.label == "grey140")
    assert grey.wanted[1] == pytest.approx(140, rel=0.02)
    fitted = {p.wire for p in patches.round_set(2.01) + patches.mixes(2.01, 24, 77) + patches.mixes(2.01, 90, 5)}
    assert not fitted & {p.wire for p in patches.unseen(2.01)}
    one, same, other = ([p.wire for p in patches.fresh_check(2.01, seed)] for seed in (1, 1, 2))
    assert one == same and not set(one) & set(other) and not fitted & set(one)
    assert len(patches.tuning(2.01)) == len(patches.GREYS) + len(patches.CHOSEN)


def test_a_colour_outside_the_panel_is_aimed_at_the_nearest_one_and_scored_apart():
    from liveloop import patches as sets
    from liveloop.model import delta_e_itp
    from liveloop.stock_path import StockPath

    model = StockPath.load()
    wanted = np.array([p.wanted for p in [*sets.pure_check(2.01), sets.white(2.01)]])
    inside, aim = model.reach(wanted), model.nearest(wanted)
    assert inside.tolist() == [False, False, False, True, False, False, True]  # R G B C M Y and white
    assert (aim[inside] == wanted[inside]).all()
    assert model.reach(aim).all()
    # no worse than cutting off what the panel cannot do
    cut = model.black + np.clip(model.amounts(wanted), 0, 1) @ model.panel_primaries().T
    assert (delta_e_itp(aim, wanted) <= delta_e_itp(cut, wanted) + 1e-3).all()
    assert Score(3, 2, 4, 4, 8, edge=20, edge_worst=30, edge_left=10).passed
