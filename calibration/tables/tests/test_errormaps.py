"""The error maps: the committed pictures are what the generator draws, and the dots are the readings behind the published scores."""

import json
import math
import re

import numpy as np
import pytest
from tables import common, errormaps, journey, reference

DOCS = errormaps.OUT.parent


@pytest.fixture(scope="module")
def modes():
    return errormaps.load()


def changed_file(tmp_path, change):
    data = json.loads(errormaps.READINGS.read_text(encoding="utf-8"))
    change(data["modes"])
    path = tmp_path / "hdr-modes.json"
    path.write_text(json.dumps(data))
    return path


def test_the_committed_pictures_are_what_the_generator_draws(capsys):
    assert errormaps.main(["--check"]) == 0, capsys.readouterr().out


def test_check_finds_a_changed_picture(tmp_path):
    assert errormaps.main(["--out", str(tmp_path)]) == 0
    assert errormaps.main(["--out", str(tmp_path), "--check"]) == 0
    path = tmp_path / "colour-error-by-mode.svg"
    path.write_text(path.read_text().replace("Vivid", "vivid"))
    assert errormaps.main(["--out", str(tmp_path), "--check"]) == 1


def test_the_readings_give_the_published_scores(modes):
    errormaps.verify(modes, journey.load())


@pytest.mark.parametrize("mode", ["normal", "vivid", "uncalibrated"])
def test_a_changed_reading_is_refused(mode, tmp_path):
    def brighter(data):
        row = next(r for r in data[mode]["rows"] if r[0] == "crimson")
        row[4:] = [v * 1.05 for v in row[4:]]

    with pytest.raises(ValueError, match=mode):
        errormaps.verify(errormaps.load(changed_file(tmp_path, brighter)), journey.load())


def test_dells_modes_are_scored_by_the_rule_of_the_journey(modes):
    for name in errormaps.SHOWN[:4]:
        mode = modes[name]
        theirs = journey.rule(mode.signal, mode.XYZ)
        for which in ("greys", "colours"):
            assert mode.score(mode.error(), which) == pytest.approx(theirs[which])


def test_every_colour_outside_the_panel_is_drawn_as_a_square(modes):
    published = reference.score(*common.scored(common.recorded("reference")[1]))["outside the panel"]
    mode = modes["reference"]
    outside = mode.error()[~mode.can & ~mode.grey]
    assert (len(outside), outside.max()) == (published[0], pytest.approx(published[2]))
    chart = errormaps.Svg(100, 100, "")
    errormaps.dot(chart, 50, 50, 30, False)
    assert "<circle" not in "".join(chart.parts)


def test_the_first_four_modes_read_the_same_colours():
    data = json.loads(errormaps.READINGS.read_text(encoding="utf-8"))["modes"]
    asked = [[row[:4] for row in data[k]["rows"]] for k in errormaps.SHOWN[:4]]
    assert asked[0] == asked[1] == asked[2] == asked[3] and len(asked[0]) == 43


def test_the_area_of_a_dot_is_the_error():
    assert errormaps.radius(80) / errormaps.radius(20) == pytest.approx(2, abs=0.01)
    assert math.isclose(errormaps.radius(1), errormaps.SIZE)


def test_brightness_alone_is_no_error_of_colour(modes):
    mode = modes["normal"]
    wanted = mode.wanted
    same_colour = errormaps.Mode("", "", mode.signal, wanted * 1.7, mode.can, mode.dark, mode.limit)
    assert np.allclose(same_colour.error_of_colour(), 0, atol=1e-6) and same_colour.error().min() > 5


def test_the_page_quotes_the_numbers_of_the_maps(modes):
    page = (DOCS / "calibration.md").read_text(encoding="utf-8")
    part = page.split("## Which colours are off")[1].split("\n## ")[0]
    for name in ("normal", "vivid", "calibrated", "zoned"):
        mode = modes[name]
        alone = mode.score(mode.error_of_colour(), "colours")
        whole = mode.score(mode.error(), "colours")
        text = " | ".join(errormaps.pair(s) for s in (whole, alone))
        assert text in part, (name, text)
    assert f"| not scored | {errormaps.pair(modes['pleasing'].score(modes['pleasing'].error_of_colour(), 'colours'))}" in part
    times = {k: (m.XYZ[:, 1] / m.wanted[:, 1])[m.counted & ~m.grey] for k, m in modes.items()}
    assert f"{times['vivid'].min():.1f} to {times['vivid'].max():.1f} times" in part
    assert f"{times['pleasing'].min():.1f} to {times['pleasing'].max():.1f} times" in part
    assert f"{(times['normal'] < 1).sum()} of the {len(times['normal'])}" in part


def test_the_page_quotes_the_worst_red_before_and_after(modes):
    page = (DOCS / "calibration.md").read_text(encoding="utf-8")
    rows = json.loads(errormaps.READINGS.read_text(encoding="utf-8"))["modes"]["normal"]["rows"]
    crimson = next(r[1:4] for r in rows if r[0] == "crimson")
    found = []
    for name in ("normal", "calibrated"):
        at = np.flatnonzero((np.abs(modes[name].signal - crimson) < 1e-9).all(axis=1))
        found.append(modes[name].error()[at[0]])
    assert f"from {found[0]:.0f} to {found[1]:.1f}" in page
    greys = modes["calibrated"].score(modes["calibrated"].error(), "greys")
    assert f"greys {errormaps.pair(greys)}" in page


def test_every_picture_is_on_the_page_with_a_text():
    page = (DOCS / "calibration.md").read_text(encoding="utf-8")
    for name in errormaps.DRAWN:
        assert re.search(r"!\[[^\]]{60,}\]\(images/" + name + r"\.svg\)", page), name
