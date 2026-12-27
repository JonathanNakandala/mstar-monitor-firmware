"""The picture of the refresh ranges: the committed file, and that it shows what the table on the page says."""

import copy
import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_refresh_ranges", REPO / "scripts" / "gen_refresh_ranges.py")
ranges = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ranges)
DATA = json.loads(ranges.DATA.read_text(encoding="utf-8"))
PAGE = (REPO / "docs/monitors/edids.md").read_text(encoding="utf-8")


def test_the_committed_picture_is_the_one_drawn():
    assert ranges.main(["--check"]) == 0


def test_a_changed_value_makes_the_picture_out_of_date(monkeypatch, tmp_path):
    data = copy.deepcopy(DATA)
    data["monitors"][0]["measured"]["edid"][0]["range"] = ["29 to 87 Hz"]
    path = tmp_path / "tables.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(ranges, "DATA", path)
    assert ranges.main(["--check"]) == 1


def test_the_rows_are_those_of_the_table_on_the_page():
    table = PAGE.split("<!-- begin generated: edid-modes -->")[1].split("<!-- end")[0]
    lines = [[c.strip() for c in row.strip("|").split("|")] for row in table.strip().splitlines()[2:]]
    drawn = [r for r in ranges.rows(DATA) if r["input"]]
    assert [(line[0], line[1]) for line in lines] == [(r["name"], r["input"]) for r in drawn]
    for line, row in zip(lines, drawn, strict=True):
        assert sorted({int(v) for v in re.findall(r"at (\d+) Hz", line[2])}) == row["main"]
        assert re.findall(r"at (\d+) Hz", line[3]) == [str(row["top"])]
        for cell, kind in zip(line[4:7], ("range", "freesync", "vrr"), strict=True):
            assert sorted((int(a), int(b)) for a, b in re.findall(r"(\d+) to (\d+) Hz", cell)) == row[kind]


def test_every_range_has_a_bar_and_a_monitor_without_edid_says_so():
    drawn = ranges.picture(DATA)
    for kind, colour in ranges.KINDS:
        bars = sum(len(r[kind]) for r in ranges.rows(DATA) if r["input"])
        assert drawn.count(f'height="{ranges.BAR:.1f}" fill="{colour}"') == bars + 1  # and one in the legend
    without = [m["name"] for m in DATA["monitors"] if not m["measured"]["edid"]]
    assert without == ["LG 27GL850"]
    assert drawn.count("not found") == len(without)


def test_what_the_page_says_about_the_picture():
    rows = {(r["name"], r["input"]): r for r in ranges.rows(DATA)}
    dough = rows["Dough Spectrum One, ES07D02", "HDMI"]
    assert (dough["top"], max(high for _, high in dough["range"])) == (280, 255)
    projector = rows["Dell S718QL (projector)", "HDMI"]
    assert (projector["range"], projector["top"]) == ([(24, 120)], 60)
    assert rows["LG 28MQ780", "HDMI"]["range"] == [(59, 61)]


@pytest.mark.parametrize("edit", [{"range": ["48 to 1440 Hz"]}, {"range": ["144 to 48 Hz"]}, {"freesync": ["about 60"]}, {"top": "fast"}])
def test_a_value_that_cannot_be_drawn_is_refused(edit):
    data = copy.deepcopy(DATA)
    data["monitors"][0]["measured"]["edid"][0].update(edit)
    with pytest.raises(SystemExit):
        ranges.picture(data)
