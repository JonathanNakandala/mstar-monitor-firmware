"""measure.py against a fake meter and patch window. The clock and every process are replaced."""

import csv

import measure
import pytest


class World:
    """A fake clock, patch window and meter that share one event log."""

    def __init__(self, read_s=0.5):
        self.now, self.read_s, self.events = 1000.0, read_s, []

    def clock(self):
        return self.now

    def sleep(self, s):
        self.events.append(("sleep", round(s, 3)))
        self.now += s


class FakePatches:
    banner = "ready fake"

    def __init__(self, world):
        self.world, self.closed = world, False

    def send(self, command):
        self.world.events.append(("send", command))
        return "ok headroom=1.0 rect=0,0,1,1" if command == "info" else "ok"

    def close(self):
        self.closed = True


class FakeMeter:
    def __init__(self, world):
        self.world, self.closed = world, False

    def read(self):
        self.world.events.append(("read", round(self.world.now, 3)))
        self.world.now += self.world.read_s
        return (10.0, 20.0, 30.0, 20.0, 0.2, 0.3)

    def close(self):
        self.closed = True


class FakeProc:
    def terminate(self):
        pass


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr(measure.subprocess, "Popen", lambda *a, **k: FakeProc())

    def go(*argv, read_s=0.5):
        world = World(read_s)
        path = measure.main([*argv, "-X", "m.ccss", "--gap", "1", "--execute"],
                            open_patches=lambda: FakePatches(world),
                            open_meter=lambda: FakeMeter(world), clock=world.clock,
                            sleep=world.sleep, results=tmp_path)
        with path.open() as handle:
            return world, list(csv.DictReader(handle))

    return go


def shows(world):
    return [e[1] for e in world.events if e[0] == "send" and e[1].startswith("show")]


def test_e1_patch_sequence_and_columns(run):
    world, rows = run("e1")
    labels = [r["label"] for r in rows if r["phase"] == "settled"]
    per_level = ["R", "G", "B", "RG", "GB", "RB", "RGB", "G{}_others0.1", "G{}_others0.25",
                 "G{}_others0.5"]
    expected = [name.format(n) if "{" in name else f"{name}{n}"
                for n in (100, 400) for name in per_level]
    assert labels == expected
    chans = {r["label"]: tuple(float(r[c]) for c in "rgb") for r in rows}
    assert chans["RG100"] == (1, 1, 0) and chans["G400_others0.25"] == (0.25, 1, 0.25)
    r = rows[0]
    assert r["series"] == "e1" and r["settle_s"] == "6.0" and r["ccss"] == "m.ccss"
    assert r["window_pct"] == "10" and float(r["code_r"]) > 0 and r["code_g"] == "0.000000"
    assert len(shows(world)) == 20 and all(s.endswith(" 10") for s in shows(world))


def test_e1_settle_is_honoured_and_black_between_patches(run):
    world, rows = run("e1", "--settle", "9")
    settled = [r for r in rows if r["phase"] == "settled"]
    assert all(float(r["t_start_s"]) >= 9 for r in settled) and settled[0]["settle_s"] == "9.0"
    sends = [e[1] for e in world.events if e[0] == "send" and e[1] != "info"]
    assert sends[0] == "black" and sends[1].startswith("show") and sends[2] == "black"


def test_default_settle_stays_three_for_old_series_six_for_new(run):
    _, rows = run("check")
    assert rows[1]["settle_s"] == "3.0" and float(rows[1]["t_start_s"]) >= 3
    _, rows = run("e3")
    assert rows[0]["settle_s"] == "6.0"


def test_e3_windows(run):
    world, rows = run("e3")
    assert [(r["label"], r["window_pct"]) for r in rows if r["phase"] == "immediate"] == [
        (f"{k}100_w{w}", str(w)) for w in (1, 4, 10, 25) for k in "GW"]
    assert [float(s.split()[-1]) for s in shows(world)] == [1, 1, 4, 4, 10, 10, 25, 25]
    g, w = [s.split() for s in shows(world)[:2]]
    assert g[1] == "0.0" and g[2] != "0.0" and g[3] == "0.0" and w[1] == w[2] == w[3] != "0.0"


def test_e2_switches_directly_and_reads_back_to_back(run):
    world, rows = run("e2", "--levels", "100", "--watch", "2", "--hold", "5", read_s=0.5)
    sends = [e[1].split()[0] for e in world.events if e[0] == "send" and e[1] != "info"]
    # black once at the start and once at the end: no black between W, G and W
    assert sends == ["black", "show", "show", "show", "black"]
    phases = [r["phase"] for r in rows]
    assert phases == ["pre_W"] + ["to_G"] * 4 + ["G_settled"] + ["to_W"] * 4 + ["W_settled"]
    to_g = [r for r in rows if r["phase"] == "to_G"]
    assert float(to_g[0]["t_start_s"]) == 0 and float(to_g[0]["t_end_s"]) == 0.5  # the meter's limit
    assert [r["label"] for r in rows if r["phase"] == "G_settled"] == ["G100"]
    assert float(next(r for r in rows if r["phase"] == "G_settled")["t_start_s"]) >= 2
    assert all(r["series"] == "e2" for r in rows)


def test_e2_default_levels_100_and_400(run):
    _, rows = run("e2", "--watch", "1", "--hold", "2")
    assert {r["label"] for r in rows} == {"W100", "G100", "W400", "G400"}


def test_one_colour_channel_option(run):
    _, rows = run("one", "--channel", "C", "--nits", "400", "--window", "4")
    assert tuple(float(rows[0][c]) for c in "rgb") == (0, 1, 1)
    assert float(rows[0]["window_pct"]) == 4
    _, rows = run("one", "--channels", "0.1,1,0.1")
    assert rows[0]["r"] == "0.1"
    _, rows = run("one")
    assert [float(rows[0][c]) for c in "rgb"] == [1, 1, 1]
    with pytest.raises(SystemExit):
        run("one", "--channel", "Q")
    with pytest.raises(SystemExit):
        run("one", "--channels", "2,0,0")


def test_fast_flag_adds_non_adaptive_integration(monkeypatch):
    seen = []
    monkeypatch.setattr(measure.pty, "fork", lambda: (0, 5))
    monkeypatch.setattr(measure.os, "execv", lambda cmd, argv: seen.append(list(argv)) or (_ for _ in ()).throw(RuntimeError))
    for fast in (False, True):
        with pytest.raises(RuntimeError):
            measure.Spotread(None, fast)
    assert "-Y" not in seen[0] and seen[1][seen[1].index("-Y") + 1] == "A"


@pytest.mark.parametrize("name", measure.SERIES)
def test_measure_is_a_dry_run_without_execute(name, monkeypatch, tmp_path, capsys):
    """No meter, no patch window, no compile, no caffeinate, no results directory."""
    def refuse(*a, **k):
        raise AssertionError("dry run started a process")

    monkeypatch.setattr(measure.subprocess, "Popen", refuse)
    monkeypatch.setattr(measure.subprocess, "run", refuse)
    monkeypatch.setattr(measure.pty, "fork", refuse)
    results = tmp_path / "results"
    mode = ["--mode", "sdr10"] if name == "colours" else []
    assert measure.main([name, *mode], results=results) is None  # no -X needed for a dry run
    out = capsys.readouterr().out
    assert "Dry run: nothing was opened" in out and not results.exists()


def test_dry_run_lists_the_e1_sequence_and_time(capsys):
    measure.main(["e1"])
    out = capsys.readouterr().out
    for label in ("R100", "RGB400", "G100_others0.1", "G400_others0.5"):
        assert label in out
    assert "20 patches" in out and "window 10%" in out
    # (2 s gap + 6 s settle + 0.3 s read) * 20 = 2.8 min
    assert "about 2.8 min" in out


def test_dry_run_describes_e2_and_one(capsys):
    measure.main(["e2", "--levels", "100"])
    assert "W100 held 10 s" in capsys.readouterr().out
    measure.main(["one", "--nits", "200", "--channels", "0.1,1,0.1"])
    assert "0.1,1,0.1" in capsys.readouterr().out


def test_execute_needs_the_meter_correction_file(tmp_path):
    with pytest.raises(SystemExit):
        measure.main(["check", "--execute"], results=tmp_path)


def test_patch_window_receives_nothing_but_show_black_info(run):
    for name in ("e1", "e3"):
        world, _ = run(name)
        assert {e[1].split()[0] for e in world.events if e[0] == "send"} <= {"show", "black", "info"}


def test_the_patch_window_gets_the_name_of_the_screen(monkeypatch, tmp_path, capsys):
    started = []

    class Process:
        stdin = None

        def __init__(self, command, **options):
            started.append(command)
            self.stdout = self

        def readline(self):
            return "ready"

    monkeypatch.setattr(measure.subprocess, "Popen", Process)
    monkeypatch.setattr(measure.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(measure, "HERE", tmp_path)
    (tmp_path / "patch.swift").write_text("")
    measure.Patches("pq")
    measure.Patches("pq", "Other 27")
    assert [c[1:] for c in started] == [["pq", "UP2718Q"], ["pq", "Other 27"]]
    measure.main(["check", "--screen", "Other 27"])
    assert "screen Other 27" in capsys.readouterr().out


def test_the_screen_option_reaches_the_patch_window(monkeypatch, tmp_path):
    asked = []

    class Stop(Exception):
        pass

    def window(mode, screen):
        asked.append((mode, screen))
        raise Stop

    for name in ("spotread", "m.ccss"):
        (tmp_path / name).write_text("")
    monkeypatch.setattr(measure, "SPOTREAD", tmp_path / "spotread")
    monkeypatch.setattr(measure.sys, "platform", "darwin")
    monkeypatch.setattr(measure, "Patches", window)
    monkeypatch.setattr(measure.subprocess, "Popen", lambda *a, **k: FakeProc())
    with pytest.raises(Stop):
        measure.main(["check", "--screen", "Other 27", "-X", str(tmp_path / "m.ccss"), "--execute"], results=tmp_path)
    assert asked == [("pq", "Other 27")]


def test_a_ccmx_reaches_spotread_as_a_ccss_does(monkeypatch):
    seen = []
    monkeypatch.setattr(measure.pty, "fork", lambda: (0, 5))
    monkeypatch.setattr(measure.os, "execv", lambda cmd, argv: seen.append(list(argv)) or (_ for _ in ()).throw(RuntimeError))
    for name in ("a.ccss", "b.ccmx"):
        with pytest.raises(RuntimeError):
            measure.Spotread(measure.Path(name))
    assert [argv[argv.index("-X") + 1] for argv in seen] == ["a.ccss", "b.ccmx"]


@pytest.mark.parametrize(("name", "exists", "words"), [("m.icc", True, "not the meter"), ("m.icm", True, "not the meter"),
                                                       ("m.edr", True, "oeminst"), ("m.txt", True, "ccmx file"),
                                                       ("m.ccmx", False, "no such file"), ("m.ccmx", True, None), ("m.CCSS", True, None)])
def test_a_wrong_correction_is_refused_before_anything_opens(monkeypatch, tmp_path, name, exists, words):
    def refuse(*a, **k):
        raise AssertionError("opened something")

    monkeypatch.setattr(measure, "SPOTREAD", tmp_path / "spotread")
    monkeypatch.setattr(measure.sys, "platform", "darwin")
    monkeypatch.setattr(measure.subprocess, "Popen", refuse)
    (tmp_path / "spotread").write_text("")
    if exists:
        (tmp_path / name).write_text("")
    if words is None:
        measure.check_tools(tmp_path / name)
    else:
        with pytest.raises(SystemExit, match=words):
            measure.main(["check", "-X", str(tmp_path / name), "--execute"], results=tmp_path / "out")
        assert not (tmp_path / "out").exists()


def test_other_systems_and_a_missing_argyll_are_named(monkeypatch, tmp_path):
    monkeypatch.setattr(measure, "SPOTREAD", tmp_path / "spotread")
    monkeypatch.setattr(measure.sys, "platform", "win32")
    with pytest.raises(SystemExit, match="Mac only"):
        measure.check_tools(None)
    monkeypatch.setattr(measure.sys, "platform", "darwin")
    with pytest.raises(SystemExit, match="spotread is not at"):
        measure.check_tools(None)


def test_no_correction_and_a_correction_exclude_each_other(tmp_path):
    with pytest.raises(SystemExit):
        measure.main(["check", "--no-correction", "-X", "m.ccss", "--execute"], results=tmp_path)


def test_colours_are_the_sdr_check_colours(run):
    _, rows = run("colours", "--mode", "sdr10")
    settled = {r["label"]: r for r in rows if r["phase"] == "settled"}
    assert len(settled) == 50 and "0-0-0" in settled
    red, mixed = settled["255-0-0"], settled["194-150-130"]
    assert (float(red["code_r"]), float(red["code_g"]), red["requested_nits"]) == (1, 0, "")
    assert [round(float(mixed[c]) * 255) for c in ("code_r", "code_g", "code_b")] == [194, 150, 130]
    with pytest.raises(SystemExit, match="sdr10"):
        measure.main(["colours"])


def test_a_brighter_monitor_can_be_read(run):
    assert run("check", "--max-nits", "25")[1]
    with pytest.raises(RuntimeError, match="max-nits"):
        run("check", "--max-nits", "15")
