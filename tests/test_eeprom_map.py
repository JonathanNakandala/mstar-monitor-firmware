"""scripts/gen_eeprom_map.py: the committed picture is its output, and the page's table must fit it."""

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gen_eeprom_map", REPO / "scripts/gen_eeprom_map.py")
eemap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(eemap)


def changed(tmp_path: Path, old: str, new: str) -> Path:
    text = eemap.PAGE.read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "eeprom.md"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return path


def test_committed_picture_is_the_generator_output():
    assert eemap.SVG.read_text(encoding="utf-8") == eemap.build(), "run scripts/gen_eeprom_map.py"


def test_the_map_covers_the_whole_memory_once():
    items, size = eemap.regions(eemap.PAGE.read_text(encoding="utf-8"), json.loads(eemap.DATA.read_text(encoding="utf-8")))
    assert size == 131072
    assert items[0]["start"] == 0 and items[-1]["end"] == size
    assert all(a["end"] == b["start"] for a, b in zip(items, items[1:]))
    assert sum(eemap.totals(items).values()) == size


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("| `0x00C01` to `0x00C04` | 4 |", "| `0x00C01` to `0x00C04` | 5 |"),
        ("| `0x00C01` to `0x00C04` | 4 |", "| `0x00C01` to `0x00C05` | 5 |"),
        ("| [Picture settings](#picture-settings)", "| Something else"),
        ("| `0x1D36A` to `0x1D377` | 14 |", "| `0x1D36B` to `0x1D377` | 13 |"),
        ("(131,072 bytes)", "(8,192 bytes)"),
        ("## Regions\n", "## Areas\n"),
    ],
)
def test_a_page_that_no_longer_fits_is_refused(tmp_path, old, new):
    with pytest.raises(ValueError):
        eemap.build(changed(tmp_path, old, new))


def test_a_changed_mark_changes_the_picture(tmp_path):
    page = changed(tmp_path, "| One check byte | Inferred |", "| One check byte | Code |")
    assert eemap.build(page) != eemap.build()


def test_the_check_option_notices_a_stale_picture(tmp_path, monkeypatch):
    old = tmp_path / "old.svg"
    old.write_text("<svg/>", encoding="utf-8")
    monkeypatch.setattr(eemap, "SVG", old)
    monkeypatch.setattr(eemap, "ROOT", tmp_path)
    assert eemap.main(["--check"]) == 1


def test_no_word_about_what_a_unit_holds():
    text = eemap.build()
    assert "Protected and identity areas: not examined" in text
    assert "blank" not in text.lower()
