"""The command line: on the made-up monitor, and on your own Dell UP2718Q file if there is one in firmware-library/."""

from __future__ import annotations

from pathlib import Path

import pytest

from osd_sim import __main__ as command
from osd_sim import boxes, placement, resources
from osd_sim.menu import Menu
from osd_sim.paint import Tree
from osd_sim.tests import made_up

REAL = Path(__file__).resolve().parents[3] / command.DEFAULT


@pytest.fixture
def run(monkeypatch, capsys):
    monkeypatch.setattr(resources.FirmwareImage, "read", lambda path: made_up.Image())
    monkeypatch.setattr(command, "soc_of", lambda image: "none")

    def go(*args) -> tuple[int, str, str]:
        code = command.main([str(a) for a in args])
        return code, *capsys.readouterr()

    return go


def test_check(run):
    code, out, _ = run("check")
    assert code == 0 and "1100, 1, 1, 3, 1, 1 windows" in out and "categories: Picture, Shape, Others" in out


def test_press(run, tmp_path):
    code, out, _ = run("press", tmp_path / "a", "ok", "down")
    assert code == 0 and "2  down: Picture: to 'Shape'" in out
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == ["01-ok.png", "02-down.png", "viewer.html"]
    code, _, err = run("press", tmp_path / "a", "ok")
    assert code == 2 and "name a new folder" in err


def test_edit(run, tmp_path):
    code, out, _ = run("edit", tmp_path / "e", "--colour", "333333=224466", "--text", "3=Blobs", "--name", "try")
    assert code == 0 and "colour 333333 -> 224466: 2 places" in out and "refuses such a change" in out
    assert sorted(p.name for p in (tmp_path / "e").iterdir()) == ["after.png", "before.png", "difference.png", "menu.toml"]
    code, out, _ = run("edit", tmp_path / "t", "--text", "3=Blobs")
    assert code == 0 and "refuses such a change" not in out
    code, _, err = run("edit", tmp_path / "n")
    assert code == 2 and "nothing was changed" in err and not (tmp_path / "n").exists()


@pytest.fixture(scope="module")
def dell():
    if not REAL.is_file():
        pytest.skip(f"needs your own Dell UP2718Q dump as {command.DEFAULT}")
    return resources.Resources.read(REAL)


def test_dell_tables(dell):
    assert [p.n_windows for p in dell.tables.pages[1:]] == [1221, 50, 5, 291, 3, 111]
    assert len(dell.pictures.bitmaps) == 169 and [len(texts) for texts in dell.strings.languages] == [334] * 8
    tree = Tree(dell.tables.places[0])
    assert placement.of_menu(tree) == (2405, 1351)
    assert dell.tables.pack() == dell.tables.program


def test_dell_menu(dell):
    menu = Menu(dell)
    assert menu.categories == [45, 54, 63, 72, 81, 90, 99, 108, 117]
    assert [menu.press(b) for b in ("ok", "ok", "up")][-1] == "Brightness: 74%"


def test_dell_boxes_can_all_be_drawn(dell):
    for number in boxes.BOXES:
        picture = boxes.Box(dell, number).picture()
        assert len(set(zip(*[iter(bytes(picture.buf))] * 4))) > 2, f"box {number:#x} is empty"
