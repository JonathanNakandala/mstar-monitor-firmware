"""What Dell's presets were read to do: the statements of the docs, and that the committed pictures are the ones drawn."""

import copy
import importlib.util
import json
import math
import re
from pathlib import Path

import pytest

pytest.importorskip("numpy")
REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_preset_charts", REPO / "scripts" / "gen_preset_charts.py")
charts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(charts)
DATA = json.loads(charts.READINGS.read_text())


@pytest.mark.parametrize("preset", ["Game", "Movie"])
def test_presets_act_on_signal_values(preset):
    miss = charts.misses(DATA, preset)
    assert miss["signal"] == pytest.approx(0.013, abs=0.001)
    assert miss["light"] > 0.1


def test_red_in_game():
    light = dict(zip(DATA["signal"], charts.panel_light(DATA, "Game"), strict=True))
    assert light["red"][0] == pytest.approx(0.56, abs=0.005)
    assert light["white"][0] == pytest.approx(1, abs=0.005)


def test_table_of_whites_is_the_readings():
    page = (REPO / "docs/chip/modes.md").read_text()
    for name, read in DATA["temperatures"].items():
        x, y, level = re.search(rf"^\| {name} \| ([\d.]+), ([\d.]+) \| [\d,]+ K \| (\d+) \|$", page, re.M).groups()
        assert charts.xy(read["white"]) == pytest.approx((float(x), float(y)), abs=0.0006)
        assert read["white"][1] == pytest.approx(int(level), abs=0.6)


def test_table_of_colour_spaces_is_the_readings():
    page = (REPO / "docs/chip/modes.md").read_text()
    for name, score in charts.space_scores(DATA).items():
        row = re.search(rf"^\| {name} \| power [^|]+ \| ([\d.]+) / ([\d.]+) \| ([\d.]+) / ([\d.]+) \| ([\d.]+) \| (\d+) \|$", page, re.M)
        found = [*score["greys"], *score["colours"]]
        assert [float(v) for v in row.groups()[:4]] == pytest.approx(found, abs=0.051)
        assert float(row[5]) == pytest.approx(charts.grey_power(DATA, name), abs=0.006)
        assert int(row[6]) == pytest.approx(DATA["spaces"][name]["white"][1], abs=0.6)


def test_dci_p3_is_the_cinema_one():
    white = charts.xy(DATA["spaces"]["DCI-P3"]["white"])
    assert math.dist(white, charts.CINEMA) < math.dist(white, charts.D65)
    assert charts.grey_power(DATA, "DCI-P3") > 2.5


def test_the_committed_pictures_are_the_ones_drawn():
    drawn = charts.pictures(DATA)
    changed = copy.deepcopy(DATA)
    changed["presets"]["Movie"]["white"][0] *= 1.05
    changed["spaces"]["sRGB"]["white"][0] *= 1.05
    for name, text in drawn.items():
        assert (charts.IMAGES / f"{name}.svg").read_text() == text
        assert charts.pictures(changed)[name] != text
