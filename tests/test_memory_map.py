"""The memory map: drawn from the page's tables, and refused when they and the emulator's data disagree."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_memory_map", REPO / "scripts/gen_memory_map.py")
memory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(memory)


def changed(monkeypatch, tmp_path, name: str, old: str, new: str) -> None:
    path = getattr(memory, name)
    text = path.read_text(encoding="utf-8")
    assert old in text
    copy = tmp_path / path.name
    copy.write_text(text.replace(old, new), encoding="utf-8")
    monkeypatch.setattr(memory, name, copy)


def test_the_committed_picture_is_up_to_date():
    assert memory.main(["--check"]) == 0


@pytest.mark.parametrize(("name", "old", "new"), [
    ("PAGE", "0x054D0000", "0x054E0000"),
    ("PAGE", "600 MiB further", "500 MiB further"),
    ("PAGE", "Above `0x2d0000`", "Above `0x2e0000`"),
    ("BOARD", '"0xb0000ffc"', '"0xb0000ff8"'),
    ("STATISTICS", "0x0CFC_2000", "0x0CFD_2000"),
    ("REGISTERS", "`0x1702` to `0x1739`", "`0x1602` to `0x1739`")])
def test_a_changed_value_makes_the_picture_out_of_date(monkeypatch, tmp_path, name, old, new):
    changed(monkeypatch, tmp_path, name, old, new)
    assert memory.main(["--check"]) == 1


@pytest.mark.parametrize(("name", "old", "new", "words"), [
    ("PAGE", "| `0x005324F0` | `0x00800000` |", "| `0x005324F0` | `0x00700000` |", "about the heap"),
    ("PAGE", "| `0x00A00000` | | Belongs", "| `0x00A00000` | | A new area. Belongs", "no place for"),
    ("PAGE", "| `0xB0000000` upwards", "| `0xB8000000` upwards", "different windows"),
    ("PAGE", "| `0x00203800` | about", "| `0x00203000` | about", "overlap"),
    ("BOARD", '"0x200100"', '"0x300100"', "start-up code"),
    ("WINDOWS", "0xa000_0000", "0xa100_0000", "different windows")])
def test_sources_that_disagree_are_refused(monkeypatch, tmp_path, name, old, new, words):
    changed(monkeypatch, tmp_path, name, old, new)
    with pytest.raises(SystemExit, match=words):
        memory.picture()


def test_what_the_page_says_about_other_monitors():
    page = memory.PAGE.read_text(encoding="utf-8")
    boards = [json.loads(p.read_text(encoding="utf-8")) for p in memory.BOARD.parent.glob("*.json")]
    started = [b for b in boards if b.get("schema") == "emu.board/1" and (b.get("boot") or {}).get("status") == "measured"]
    assert len(started) > 9
    assert {b["boot"]["stage2"] for b in started} == {"0x1000100"} and "Boot stage 2 at `0x01000100`" in page
    others = {b["id"] for b in started if b["boot"]["prefix"] != "0x200100"}
    assert others == {"dell-s718ql"} and "`0x00180000` on the Dell S718QL" in page
    assert {b["soc"] for b in started} == set(re.findall(r"MST9U\d", page.split("## On another monitor")[1].split("## How much")[0]))
