"""Brightness by patch size: the committed picture, what may be joined by a line, and every figure the pages give."""

import csv
import json
import re

import pytest
from tables import windows

SERIES = windows.load()
DOCS = windows.OUT.parents[1]
ROOT = DOCS.parents[1]
PAGE = (DOCS / "hdr-modes.md").read_text(encoding="utf-8")
FLAT = " ".join(PAGE.split())


def points(mode, signal, state=None) -> dict:
    return dict(windows.one(SERIES, mode, signal, state)["points"])


def early(mode) -> dict:
    """The readings 3 seconds after the patch appeared, at the maximum signal."""
    path = ROOT / f"simulators/fald_sim/readings/white-windows-{mode}.csv"
    with path.open(encoding="utf-8") as f:
        return {int(r["window_pct"]): float(r["Y"]) for r in csv.DictReader(f) if r["phase"] == "settled" and r["label"] == "peak10000"}


def row(name) -> list[str]:
    return [c.strip() for c in re.search(rf"^\| {re.escape(name)} \|(.*)\|$", PAGE, re.M)[1].split("|")]


def test_the_committed_picture_is_the_one_drawn():
    assert windows.main(["--check"]) == 0


def edited(tmp_path, edit):
    data = json.loads(windows.DATA.read_text(encoding="utf-8"))
    edit(data["series"])
    path = tmp_path / "window-sizes.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_a_changed_reading_changes_the_picture(tmp_path):
    path = edited(tmp_path, lambda s: s[0]["points"][0].__setitem__(1, 512.4))
    assert windows.picture(windows.load(path)) != windows.picture(SERIES)


@pytest.mark.parametrize("edit", [
    lambda s: s[0]["points"].reverse(),
    lambda s: s[0]["points"].append([100, 300.0]),
    lambda s: s[0]["points"][0].__setitem__(0, 3),
    lambda s: s[0]["points"][0].__setitem__(1, 4124.0),
])
def test_wrong_readings_are_refused(tmp_path, edit):
    with pytest.raises(ValueError, match="signal maximum"):
        windows.load(edited(tmp_path, edit))


def test_two_runs_that_both_fit_are_not_mixed():
    with pytest.raises(ValueError, match="4 series fit"):
        windows.one(SERIES, "reference", 200, None)


def test_the_tables_of_the_page_are_the_early_readings():
    assert row("Vivid") == [f"{v:,.0f}" for size, v in sorted(early("vivid").items())]
    normal = early("normal")
    assert [float(c) for c in row("HDR Normal")] == [round(v / normal[10], 2) for size, v in sorted(normal.items())]
    assert f"({normal[10]:.0f} cd/m2)" in FLAT


def test_the_early_and_the_late_readings_differ_as_the_page_says():
    for mode in ("normal", "vivid"):
        late, first = points(mode, "maximum"), early(mode)
        assert all(abs(late[size] / first[size] - 1) < 0.02 for size in (10, 25, 50, 100))
        assert f"{late[1]:.0f} instead of {first[1]:.0f} in {mode.capitalize()}" in FLAT


def test_the_zoned_table_of_the_page():
    for signal, name in ((330, "330"), (2000, "2,000")):
        found = [r for r in re.findall(rf"^\| {name} \|(.*)\|$", PAGE, re.M) if r.count("|") == 4]
        assert [c.strip() for c in found[0].split("|")] == [f"{v:,.0f}" for v in points("zoned", signal).values()]


def test_the_other_figures_the_pages_give():
    normal, vivid = points("normal", "maximum"), points("vivid", "maximum")
    assert f"from {min(normal.values()):.0f} to {max(normal.values()):,.0f} cd/m2" in FLAT
    assert f"{normal[10]:.0f} and {vivid[10]:,.0f} here at the maximum" in FLAT
    greys = json.loads((windows.READINGS / "stock-greys.json").read_text(encoding="utf-8"))
    peaks = [max(v for _, v in greys[mode][-1:]) for mode in ("normal", "vivid")]
    assert f"{peaks[0]:.0f} and {peaks[1]:,.0f} cd/m2 at a signal of about 3,000" in FLAT
    before, after = (points("pleasing", 600, state) for state in ("look Lively, without calibration data", windows.CORRECTED))
    assert f"{before[100]:.0f} instead of {before[10]:.0f} for a signal of 600" in FLAT
    assert f"{after[2]:.0f} through {after[10]:.0f} at 10 percent to {after[100]:.0f}" in FLAT
    assert f"| Signal of 4,000 | 1,062 | {points('pleasing', 4000, windows.CORRECTED)[10]:,.0f} |" in PAGE
    zoned, bright = points("zoned", 4000), points("pleasing", 4000, "look Lively, stored calibration")
    assert f"from {zoned[2]:.0f} at 2 percent to {zoned[25]:,.0f} at 25 and {zoned[100]:.0f} at 100" in FLAT
    assert f"from {bright[2]:.0f} through {bright[10]:,.0f} at 10 percent to {bright[100]:.0f};" in FLAT


def test_reference_does_not_change_with_size():
    for s in SERIES:
        if s["mode"] == "reference":
            light = [v for _, v in s["points"]]
            assert max(light) / min(light) < 1.005
