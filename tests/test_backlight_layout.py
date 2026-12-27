"""The picture of the backlight zones: the committed file, the chips against the message length, and the page's figures."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_backlight_layout", REPO / "scripts" / "gen_backlight_layout.py")
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)
DATA = json.loads(layout.DATA.read_text(encoding="utf-8"))


def changed(monkeypatch, tmp_path, edit) -> None:
    data = json.loads(json.dumps(DATA))
    edit(data)
    path = tmp_path / "layout.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(layout, "DATA", path)


def test_the_committed_picture_is_the_one_drawn():
    assert layout.main(["--check"]) == 0


def test_a_changed_assignment_makes_the_picture_out_of_date(monkeypatch, tmp_path):
    changed(monkeypatch, tmp_path, lambda d: d["upper_half_outputs"].update(odd=[1, 8], even=[9, 16]))
    assert layout.main(["--check"]) == 1


def test_changed_spreading_makes_the_picture_out_of_date(monkeypatch):
    real = layout.spatial_blur
    monkeypatch.setattr(layout, "spatial_blur", lambda zones, _: real(zones, (100, 44, 34, 0, 0)))
    assert layout.main(["--check"]) == 1


@pytest.mark.parametrize("edit", [
    lambda d: d.update(columns=32),
    lambda d: d.update(outputs_per_chip=8),
    lambda d: d["upper_half_outputs"].update(even=[5, 12]),
])
def test_a_layout_that_does_not_fit_is_refused(monkeypatch, tmp_path, edit):
    changed(monkeypatch, tmp_path, edit)
    with pytest.raises(SystemExit):
        layout.picture()


def test_every_output_of_every_chip_lights_one_zone():
    outputs = [(chip, n) for chip, first, last in layout.assignment(DATA).values() for n in range(first, last + 1)]
    assert sorted(outputs) == [(chip, n) for chip in range(1, 25) for n in range(1, 17)]


def test_the_message_has_the_length_the_page_gives():
    m = DATA["message"]
    length = m["header"] + m["bytes_per_zone"] * DATA["columns"] * DATA["rows"] + m["trailer"]
    page = (REPO / "docs/chip/picture-hardware.md").read_text(encoding="utf-8")
    assert f"One message is {length} bytes" in page


def test_the_weights_are_those_read_from_the_firmware():
    row = next(m for m in json.loads(layout.TABLES.read_text(encoding="utf-8"))["monitors"] if m["key"] == "dell-up2718q")
    weights = layout.profiles.load("dell_up2718q", "normal").params.weights
    assert row["measured"]["fald"]["spatial weights"] == ",".join(str(w) for w in weights)
    assert layout.profiles.load("dell_up2718q", "vivid").params.weights == weights


def test_the_page_gives_the_levels_of_the_picture():
    levels = layout.neighbours().round()
    text = " ".join((REPO / "docs/chip/backlight.md").read_text(encoding="utf-8").split())
    near, second, corners = re.search(r"left and right get (\d+) percent, the second ones (\d+), the diagonal ones (\d+ to \d+)", text).groups()
    assert {levels[2, 2], levels[2, 4], levels[1, 3], levels[3, 3]} == {float(near)}
    assert {levels[2, 1], levels[2, 5], levels[0, 3], levels[4, 3]} == {float(second)}
    diagonal = [levels[r, c] for r in (0, 1, 3, 4) for c in (1, 2, 4, 5)]
    assert corners == f"{min(diagonal):.0f} to {max(diagonal):.0f}"
