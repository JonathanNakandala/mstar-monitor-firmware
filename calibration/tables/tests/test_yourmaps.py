"""The maps from your own readings, tried with made-up monitors whose errors are known. Nothing is opened."""

import csv
import json
import re

import measure
import numpy as np
import pytest
from liveloop.cie import D65, rgb_to_xyz
from liveloop.colour import pq_nits
from tables import errormaps, yourmaps
from tables.common import READINGS

P3, SRGB = (yourmaps.PRIMARIES[k] for k in ("display-p3", "srgb"))
WIDE = measure.p3.BT2020  # holds all of Display P3
DELL = ["--red", "0.6757,0.3171", "--green", "0.2065,0.7155", "--blue", "0.1433,0.063"]


def screen(command, scale=1.0, light=1.0, peak=1000.0, black=0.0, corners=WIDE, target=None):
    """XYZ a made-up monitor shows for `show R G B PERCENT`: right but for `light`, its peak, black and range."""
    signal = np.array([float(v) for v in command.split()[1:4]])
    wanted = target.xyz(signal, 0)[0] if target else rgb_to_xyz(measure.p3.BT2020, D65) @ (pq_nits(signal) * scale)
    panel = rgb_to_xyz(corners, D65)
    return panel @ np.clip(np.linalg.solve(panel, wanted) * light, 0, peak) + black * np.array([0.95, 1, 1.09])


@pytest.fixture
def shot(monkeypatch, tmp_path):
    """A CSV file that measure.py itself writes, in front of a made-up monitor."""
    state = {}

    class Window:
        banner = "ready"

        def send(self, command):
            if command.startswith("show") or command == "black":
                state["now"] = command
            return "ok headroom=5.0 rect=1x1"

        def close(self):
            pass

    class Process:
        def terminate(self):
            pass

    monkeypatch.setattr(measure.subprocess, "Popen", lambda *a, **k: Process())

    def go(name, *argv, **monitor):
        class Meter:
            def read(self):
                xyz = screen(state["now"], **monitor)
                total = xyz.sum() or 1
                return *xyz, xyz[1], xyz[0] / total, xyz[1] / total

            def close(self):
                pass

        ticks = iter(range(100000))
        path = measure.main([*argv, "--no-correction", "--execute"], open_patches=Window, open_meter=Meter, clock=lambda: next(ticks),
                            sleep=lambda s: None, results=tmp_path / "raw")
        return path.rename(tmp_path / f"{name}.csv")

    return go


def modes(*argv):
    args = yourmaps.options().parse_args([*map(str, argv), "--out", "unused"])
    files = [yourmaps.read(p, args.signal) for p in args.files]
    return yourmaps.modes_of(files, args.name or [p.stem for p in args.files], args)[0]


def refused(capsys, *argv) -> str:
    capsys.readouterr()
    assert yourmaps.main([*map(str, argv)]) == 2
    out, err = capsys.readouterr()
    assert err.startswith("error: ") and "Traceback" not in err and not out
    return err


def plain(path, rows, header="name,R,G,B,X,Y,Z"):
    path.write_text("\n".join([header, *(",".join(map(str, r)) for r in rows)]) + "\n")
    return path


def published(tmp_path, key):
    rows = json.loads((READINGS / "hdr-modes.json").read_text())["modes"][key]["rows"]
    return plain(tmp_path / f"{key}.csv", rows)


# --- the published scores --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("key", "greys", "colours"), [("normal", "21 / 29", "29 / 67"), ("vivid", "63 / 77", "79 / 100"),
                                                       ("uncalibrated", "24 / 48", "32 / 63"), ("calibrated", "2.2 / 3.4", "2.7 / 3.6")])
def test_the_dells_readings_give_the_published_scores(tmp_path, key, greys, colours):
    mode = modes(published(tmp_path, key), "--signal", "hdr", "--limit", 330, *DELL)[0]
    assert (mode.pair(mode.error(), "greys"), mode.pair(mode.error(), "colours")) == (greys, colours)
    theirs = errormaps.load()[key]
    for which in ("greys", "colours"):
        assert mode.score(mode.error(), which) == pytest.approx(theirs.score(theirs.error(), which))
        assert mode.score(mode.error_of_colour(), which) == pytest.approx(theirs.score(theirs.error_of_colour(), which))


def test_a_changed_reading_changes_the_score(tmp_path):
    path = published(tmp_path, "calibrated")
    text = path.read_text()
    line = next(v for v in text.splitlines() if v.startswith("crimson"))
    cells = line.split(",")
    path.write_text(text.replace(line, ",".join([*cells[:4], str(float(cells[4]) * 1.3), *cells[5:]])))
    mode = modes(path, "--signal", "hdr", "--limit", 330, *DELL)[0]
    assert mode.pair(mode.error(), "colours") != "2.7 / 3.6"


# --- made-up monitors, read by measure.py ----------------------------------------------------------------------------


def test_a_right_monitor_has_no_error(shot):
    mode = modes(shot("right", "p3", scale=1.7), "--host-scale", 1.7)[0]
    assert mode.error().max() < 0.05 and mode.range is None and mode.can.all()


def test_a_wrong_factor_looks_like_a_brightness_error_and_not_like_one_of_colour(shot):
    path = shot("right", "p3", scale=1.7)
    wrong, right = modes(path, "--host-scale", 2.01)[0], modes(path, "--host-scale", 1.7)[0]
    dim = modes(shot("dim", "p3", scale=2.01, light=1.7 / 2.01), "--host-scale", 2.01)[0]
    assert right.error().max() < 0.05 < 5 < wrong.error()[wrong.counted].min()
    assert wrong.error_of_colour().max() < 0.05
    assert dim.error() == pytest.approx(wrong.error(), abs=1e-3)  # nobody could tell these two apart


def test_the_factor_is_never_assumed(shot, capsys, tmp_path):
    words = refused(capsys, shot("a", "p3", scale=1.7), "--out", tmp_path / "o")
    assert all(v in words for v in ("--host-scale NUMBER", "estimate", "--colour-only")) and "2.01" not in words
    assert not (tmp_path / "o").exists()


def test_the_estimate(shot):
    good = modes(shot("a", "p3", scale=1.7), "--host-scale", "estimate")[0]
    assert good.scale == pytest.approx(1.7, rel=0.002) and "NOT reliable" not in good.factor
    dim = modes(shot("b", "p3", scale=1.7, light=0.8), "--host-scale", "estimate")[0]
    assert dim.scale == pytest.approx(1.36, rel=0.002) and dim.error().max() < 0.1  # the fault is hidden, as the help says
    raised = modes(shot("c", "p3", scale=1.7, black=3), "--host-scale", "estimate")[0]
    assert "NOT reliable" in raised.factor


def test_colour_only_needs_no_factor_and_draws_one_picture(shot, tmp_path, capsys):
    out = tmp_path / "o"
    assert yourmaps.main([str(shot("a", "p3", scale=1.7)), "--colour-only", "--out", str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["error-colour-alone.svg", "scores.txt"]
    assert "only chooses what counts" in capsys.readouterr().out


def test_a_factor_for_each_file(shot):
    a, b = shot("a", "p3", scale=1.7), shot("b", "p3", scale=1.2)
    assert all(m.error().max() < 0.05 for m in modes(a, b, "--host-scale", 1.7, 1.2))
    assert modes(a, b, "--host-scale", 1.7)[1].error().max() > 5


def test_the_brightness_limit(shot):
    dim = shot("dim", "p3", scale=2, peak=200)
    assert modes(dim, "--host-scale", 2)[0].limit == pytest.approx(202, rel=0.01)
    bright = shot("bright", "p3", scale=2, peak=5000)
    assert modes(bright, "--host-scale", 2)[0].limit == pytest.approx(803 * 1.01, rel=0.01)  # still rising: all that was asked
    assert {round(m.limit) for m in modes(dim, bright, "--host-scale", 2)} == {202}
    assert modes(bright, "--host-scale", 2, "--limit", 100)[0].limit == 101


def test_the_range_from_pure_readings(shot):
    narrow = {"scale": 1.0, "corners": SRGB, "peak": 5000}
    colours, pure = shot("colours", "p3", **narrow), shot("pure", "rgb", **narrow)
    blind, seeing = (modes(colours, "--host-scale", 1, *more)[0] for more in ((), ("--range-from", pure)))
    assert blind.range is None and seeing.range is not None
    columns = seeing.range.columns
    assert (columns / columns.sum(axis=0))[:2].T == pytest.approx(np.array(SRGB), abs=0.001)
    assert blind.error()[blind.counted].max() > 10 and seeing.error()[seeing.counted].max() < 1
    assert "outside" not in "".join(yourmaps.notes([blind], None)) and "cannot show at all look like errors" in "".join(yourmaps.notes([blind], None))


def test_display_p3_corners_of_an_hdr_signal_are_not_taken_for_the_range(shot, capsys, tmp_path):
    path = shot("a", "p3")
    assert "measure.py rgb" in refused(capsys, path, "--host-scale", 1, "--range-from", path, "--out", tmp_path / "o")


def test_the_range_from_an_edid(shot, tmp_path):
    block = bytearray(128)
    block[:8] = bytes.fromhex("00ffffffffffff00")
    block[18:20] = 1, 4
    values = [round(v * 1024) for corner in (*SRGB, D65) for v in corner]
    block[25] = sum((v & 3) << (6 - 2 * i) for i, v in enumerate(values[:4]))
    block[26] = sum((v & 3) << (6 - 2 * i) for i, v in enumerate(values[4:]))
    block[27:35] = bytes(v >> 2 for v in values)
    block[127] = -sum(block[:127]) % 256
    (tmp_path / "e.bin").write_bytes(block)
    mode = modes(shot("a", "p3", corners=SRGB, peak=5000), "--host-scale", 1, "--edid", tmp_path / "e.bin")[0]
    assert "not measured" in mode.range.source and (~mode.can).sum() > 5


# --- SDR ----------------------------------------------------------------------------------------------------------------


def test_sdr_against_the_named_target(shot):
    srgb = yourmaps.Target.named("srgb", 150)
    path = shot("sdr", "colours", "--mode", "sdr10", target=srgb)
    right, wrong = (modes(path, "--target", name)[0] for name in ("srgb", "display-p3"))
    assert right.error().max() < 0.05 and right.target.luminance == pytest.approx(150)
    assert right.range is not None and wrong.error().max() > 10
    assert "SDR" in yourmaps.notes([right], "srgb")[0] and "Not comparable with HDR" in yourmaps.notes([right], "srgb")[0]
    assert modes(path, "--target", "srgb", "--curve", "2.4")[0].error().max() > 3


def test_hdr_and_sdr_are_not_drawn_together(shot, capsys, tmp_path):
    sdr = shot("sdr", "colours", "--mode", "sdr10", target=yourmaps.Target.named("srgb", 150))
    assert "HDR and SDR files together" in refused(capsys, sdr, shot("hdr", "p3"), "--host-scale", 1, "--out", tmp_path / "o")
    assert "need --target" in refused(capsys, sdr, "--out", tmp_path / "o")
    assert "are for HDR" in refused(capsys, sdr, "--target", "srgb", "--host-scale", 2, "--out", tmp_path / "o")


# --- plain files and wrong input -------------------------------------------------------------------------------------------


GOOD = [("grey", 0.5, 0.5, 0.5, 87, 92, 100), ("grey", 0.4, 0.4, 0.4, 30, 32, 35), ("red", 0.5, 0, 0, 59, 24, 0)]


def test_a_plain_file_is_taken_as_sent(tmp_path):
    mode = modes(plain(tmp_path / "a.csv", GOOD), "--signal", "hdr")[0]
    assert mode.scale == 1 and "not given" in mode.factor and mode.labels == ("grey", "grey", "red")


@pytest.mark.parametrize(("rows", "header", "more", "words"), [
    (GOOD, "name,R,G,B,X,Y,Z", (), "does not say what its signal is"),
    (GOOD, "name,R,G,B,x,y,Y", ("--signal", "hdr"), "neither that of measure.py"),
    (GOOD, "name;R;G;B;X;Y;Z", ("--signal", "hdr"), "semicolons"),
    ([("a", 128, 0, 0, 1, 1, 1)], "name,R,G,B,X,Y,Z", ("--signal", "sdr"), "Divide 8-bit"),
    ([("a", 0.5, 0, 0, 1, "one", 1)], "name,R,G,B,X,Y,Z", ("--signal", "hdr"), "'one' is not a number"),
    ([("a", 0.5, 0, 0, 1, "nan", 1)], "name,R,G,B,X,Y,Z", ("--signal", "hdr"), "not a usable number"),
    ([("a", 0.5, 0, 0, 1, 1)], "name,R,G,B,X,Y,Z", ("--signal", "hdr"), "line 2: 6 columns"),
    ([("a", 0.5, 0, 0, 1, -4, 1)], "name,R,G,B,X,Y,Z", ("--signal", "hdr"), "negative light"),
    ([("a", 0.5, 0, 0, 0, 0, 0)], "name,R,G,B,X,Y,Z", ("--signal", "hdr"), "every reading is black"),
    ([], "name,R,G,B,X,Y,Z", ("--signal", "hdr"), "no readings"),
    (GOOD[2:], "name,R,G,B,X,Y,Z", ("--signal", "hdr"), "--limit"),
    (GOOD, "name,R,G,B,X,Y,Z", ("--signal", "sdr", "--target", "srgb"), "--luminance"),
    (GOOD, "name,R,G,B,X,Y,Z", ("--signal", "hdr", "--red", "0.64,0.33"), "go together"),
    (GOOD, "name,R,G,B,X,Y,Z", ("--signal", "hdr", "--host-scale", "201"), "not a brightness"),
    (GOOD, "name,R,G,B,X,Y,Z", ("--signal", "hdr", "--host-scale", "1", "2"), "2 values for 1 files"),
    (GOOD, "name,R,G,B,X,Y,Z", ("--signal", "hdr", "--name", "x" * 29), "too long"),
    (GOOD, "name,R,G,B,X,Y,Z", ("--signal", "hdr", "--edid", "nowhere.bin"), "nowhere.bin"),
])
def test_wrong_input_gets_an_answer(tmp_path, capsys, rows, header, more, words):
    assert words in refused(capsys, plain(tmp_path / "a.csv", rows, header), "--out", tmp_path / "o", *more)
    assert not (tmp_path / "o").exists()


def test_a_missing_file_and_a_run_that_cannot_be_drawn(shot, tmp_path, capsys):
    assert "cannot be read" in refused(capsys, tmp_path / "no.csv", "--out", tmp_path / "o")
    assert "second patch" in refused(capsys, shot("a", "e7"), "--out", tmp_path / "o")
    assert "several patch sizes" in refused(capsys, shot("b", "peak"), "--out", tmp_path / "o")
    assert "--mode linear" in refused(capsys, shot("c", "ramp", "--mode", "linear"), "--out", tmp_path / "o")


def test_only_settled_readings_count(shot):
    path = shot("a", "p3")
    rows = list(csv.DictReader(path.read_text().splitlines()))
    assert len(yourmaps.read(path).labels) == len(rows) / 2


# --- the files it writes ----------------------------------------------------------------------------------------------------


def test_nothing_is_replaced_without_force(shot, tmp_path, capsys):
    out, path = tmp_path / "o", shot("a", "p3")
    command = [str(path), "--host-scale", "1", "--out", str(out)]
    assert yourmaps.main(command) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted([*yourmaps.PICTURES.values(), yourmaps.REPORT])
    (out / "scores.txt").write_text("mine")
    capsys.readouterr()
    assert "--force" in refused(capsys, *command)
    assert (out / "scores.txt").read_text() == "mine"
    assert yourmaps.main([*command, "--force"]) == 0 and (out / "scores.txt").read_text() != "mine"


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_the_pictures_hold_every_file_and_no_word_of_the_dell(shot, tmp_path, count):
    path, out = shot("a", "p3", light=0.7), tmp_path / "o"
    names = [f"Mode <{i}>" for i in range(count)]
    assert yourmaps.main([*[str(path)] * count, "--name", *names, "--host-scale", "1", "--out", str(out)]) == 0
    for picture in yourmaps.PICTURES.values():
        text = (out / picture).read_text()
        assert all(f"Mode &lt;{i}&gt;" in text for i in range(count))
        assert not re.search(r"Dell|Reference|2\.01|one unit", text)
        high = float(re.search(r'viewBox="0 0 760 (\d+)"', text)[1])
        assert max(float(y) for y in re.findall(r'<text x="[\d.]+" y="([\d.]+)"', text)) < high
        assert max(float(x) for x in re.findall(r'<circle cx="([\d.]+)"', text)) < 760


def test_the_report_names_what_was_assumed(shot, tmp_path, capsys):
    assert yourmaps.main([str(shot("a", "p3", light=0.7)), "--host-scale", "1.5", *DELL, "--out", str(tmp_path / "o")]) == 0
    text = capsys.readouterr().out
    assert "1.5, given" in text and "typed values" in text and "from the greys" in text and "outside the range left out" in text
