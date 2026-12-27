"""The pictures of the attempts: the committed files are what the generator draws, and the results come from the readings."""

import copy
import json
import re

import numpy as np
import pytest
from tables import common, figures, journey, reference, zoned

DOCS = journey.OUT.parent


def test_the_committed_pictures_are_what_the_generator_draws():
    for name, text in journey.pictures(journey.load()).items():
        assert (journey.OUT / f"{name}.svg").read_text(encoding="utf-8") == text, f"draw again: {name}"


def test_a_changed_score_changes_the_picture():
    data = journey.load()
    changed = copy.deepcopy(data)
    changed["reference"][3]["colours"][1] += 0.3
    assert journey.pictures(changed)["calibration-journey"] != journey.pictures(data)["calibration-journey"]


@pytest.mark.parametrize(("key", "value"), [("greys", [5, 3.0, 2.0]), ("colours", [0, 1.0, 2.0]), ("greys", [5, 1.0, 300.0]),
                                            ("run", ""), ("date", "")])
def test_a_wrong_score_is_refused(tmp_path, key, value):
    data = json.loads(journey.DATA.read_text(encoding="utf-8"))
    data["zoned"][0][key] = value
    path = tmp_path / "journey.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=r"3D table"):
        journey.load(path)


def two_places(row, name):
    patches, average, worst = row[name]
    return patches, round(average, 2), round(worst, 2)


def test_the_results_are_worked_out_from_the_readings():
    data = journey.load()
    asked, xyz, _ = common.scored(common.recorded("reference")[1])
    scores = journey.rule(asked, xyz)
    for name in journey.PASS:
        assert two_places(scores, name) == tuple(data["reference"][-1][name])
    runs, check = common.recorded("zoned")
    scores = zoned.score(*common.scored(check), runs)
    for name in journey.PASS:
        assert two_places(scores, name) == tuple(data["zoned"][-1][name])


def test_the_rule_is_the_one_of_the_published_scores():
    asked, xyz, labels = common.scored(common.recorded("reference")[1])
    published = reference.score(asked, xyz, labels)
    mine = journey.rule(asked, xyz)
    for name in journey.PASS:
        assert mine[name][0] == published[name][0]
        assert np.allclose(mine[name][1:], published[name][1:])


def test_the_rows_that_the_colour_page_shows_agree():
    rows = {r["label"]: r for r in journey.load()["reference"]}
    mine = [rows[n] for n in ("Dell's HDR Normal, as sold", "Reference, not calibrated", "Also aiming at saturated colours")]
    for row, (_, greys, colours) in zip(mine, figures.RECORDED, strict=True):
        assert tuple(round(v, 1) for v in row["greys"][1:]) == greys
        assert tuple(round(v, 1) for v in row["colours"][1:]) == colours


def test_the_pages_quote_the_stock_scores_of_the_data():
    data = journey.load()
    for row in (data["reference"][0], data["vivid"]):
        quoted = " | ".join(f"{a:.0f} / {w:.0f}" for _, a, w in (row["greys"], row["colours"]))
        for page in ("calibration.md", "calibration-story.md"):
            assert re.search(re.escape(quoted), (DOCS / page).read_text(encoding="utf-8")), (page, quoted)
