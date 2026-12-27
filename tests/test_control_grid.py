"""The grid of all control codes: nothing vanishes, and "not checked" never looks like "no"."""

import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import control_grid  # noqa: E402
import gen_control_codes as codes  # noqa: E402

FOLDER = REPO / "docs" / "control-codes"


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    return Path(shutil.copytree(FOLDER, tmp_path / "control-codes"))


def cells(root: Path) -> dict:
    _, monitors = codes.load(root)
    return control_grid.grid(monitors, {stem: set(codes.advertised(d["monitor"]["vcp"])) for stem, d in monitors.items()})


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_every_code_and_monitor_of_the_data_is_drawn():
    _, monitors = codes.load(FOLDER)
    svg = (FOLDER / "images/control-grid.svg").read_text(encoding="utf-8")
    everything = {c["code"] for d in monitors.values() for c in d["code"]}
    drawn = [c for _, group in control_grid.groups(cells(FOLDER)) for c in group]
    assert sorted(drawn) == sorted(everything)
    assert all(svg.count(f">{c}</text>") == 1 for c in everything)
    for d in monitors.values():
        assert svg.count(f">{d['monitor']['name'].split(' (')[0]}</text>") == 2


def test_a_changed_mark_is_noticed(copy, capsys):
    assert codes.main(["--check", "--root", str(copy)]) == 0
    edit(copy / "data/lg-28mq780.toml", 'read = "unknown"', 'read = "emulator"')
    assert codes.main(["--check", "--root", str(copy)]) == 1
    assert "control-grid.svg" in capsys.readouterr().out


def test_a_new_monitor_and_a_new_code_appear(copy):
    text = (copy / "data/_template.toml").read_text(encoding="utf-8")
    text = text.replace("[[code]]\ncode = \"60\"", "[[code]]\ncode = \"33\"\nname = \"Odd\"\nread = \"code\"\nset = \"unknown\"\n\n[[code]]\ncode = \"60\"")
    (copy / "data/acme-x27.toml").write_text(text, encoding="utf-8")
    assert codes.main(["--root", str(copy)]) == 0
    svg = (copy / "images/control-grid.svg").read_text(encoding="utf-8")
    assert svg.count(">Maker and model</text>") == 2 and svg.count(">33</text>") == 1 and "read in the program only" in svg
    assert 'viewBox="0 0 8' in svg  # wider, so that eight monitors fit


def test_silence_is_a_no_only_where_every_code_was_asked():
    asked, not_asked = {"read_sweep": True}, {"read_sweep": False}
    assert control_grid.state(asked, None) == "no-answer"
    assert control_grid.state(not_asked, None) == "unchecked"
    assert control_grid.state(not_asked, {"read": "unknown", "set": "unknown"}) == "unchecked"
    assert control_grid.state(not_asked, {"read": "none", "set": "code"}) == "set-only"
    assert control_grid.state(asked, {"read": "emulator", "set": "monitor"}) == "seen"
    table = cells(FOLDER)
    assert {what for row in table.values() for stem, (_, what) in row.items() if stem == "lg-28mq780"} == {"unchecked"}
    assert [c for c, row in table.items() if row["samsung-odyssey-g5"][1] != "unchecked"] == ["10", "60"]


def test_the_numbers_on_the_page():
    table = cells(FOLDER)
    page = (FOLDER / "index.md").read_text(encoding="utf-8")
    _, common = control_grid.groups(table)[0]
    unlisted = [c for c in control_grid.groups(table)[2][1] if sum(w in ("seen", "emulator") for _, w in table[c].values()) == 5]
    assert f"Grid of {len(table)} control codes on {len(table['10'])} monitors. {len(common)} codes are in every" in page
    assert f"Another {len(unlisted)} standard codes are in no list" in page
