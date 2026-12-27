"""The monitor family map: the committed picture, what its data says against the pages, and that no monitor page is forgotten."""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_family_map", REPO / "scripts" / "gen_family_map.py")
family = importlib.util.module_from_spec(spec)
spec.loader.exec_module(family)
DATA = json.loads(family.DATA.read_text(encoding="utf-8"))


def changed(monkeypatch, tmp_path, name: str, edit) -> None:
    data = json.loads(getattr(family, name).read_text(encoding="utf-8"))
    edit(data)
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(family, name, path)


def test_the_committed_picture_is_the_one_drawn():
    assert family.main(["--check"]) == 0


def test_every_monitor_page_is_on_the_map_or_left_out_with_a_reason():
    pages = {f"monitors/{p.name}" for p in (REPO / "docs" / "monitors").glob("*.md")}
    shown = {m["page"] for m in DATA["monitors"]}
    assert pages - shown == set(DATA["left_out"])
    assert all(DATA["left_out"].values())


def test_each_entry_says_what_its_page_says():
    for entry in DATA["monitors"] + DATA["relations"]:
        page = " ".join((REPO / "docs" / entry["page"]).read_text(encoding="utf-8").split())
        for words in entry["says"]:
            assert " ".join(words.split()) in page, f"{entry['page']}: {words}"


def test_shared_tables_come_from_the_grid_data():
    monitors, _ = family.load()
    assert family.shared_pairs(monitors) == {
        ("ktc-m27p20p", "cooler-master-gp27u"): "same backlight curves",
        ("lg-28mq780", "lg-27gp950"): "same backlight curves and panel corner points"}


@pytest.mark.parametrize(("name", "edit"), [
    ("DATA", lambda d: d["monitors"][0].update(versions="M2T999")),
    ("DATA", lambda d: d["relations"][0].update(words=["the same"])),
    ("TABLES", lambda d: d["monitors"][0]["measured"].update(overdrive="other")),
])
def test_a_changed_value_makes_the_picture_out_of_date(monkeypatch, tmp_path, name, edit):
    changed(monkeypatch, tmp_path, name, edit)
    assert family.main(["--check"]) == 1


@pytest.mark.parametrize(("name", "edit"), [
    ("SHARING", lambda d: d["rows"]["Backlight curve, Vivid"].__setitem__(d["monitors"].index("LG 28MQ780"), "Z")),
    ("TABLES", lambda d: d["monitors"][0]["hand"].update(chip="MST9U9")),
    ("TABLES", lambda d: d["monitors"].append({**d["monitors"][0], "key": "new-monitor"})),
    ("DATA", lambda d: d["monitors"][0].update(key="not-placed")),
])
def test_input_the_map_cannot_show_is_refused(monkeypatch, tmp_path, name, edit):
    changed(monkeypatch, tmp_path, name, edit)
    with pytest.raises(SystemExit):
        family.picture()
