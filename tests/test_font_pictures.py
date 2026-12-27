"""The pictures with Roboto letters: the letters, the drawing of one, and the text demo in the emulator.

The last test needs the compiler, the emulator and Dell's update file, and is skipped without them (see test_drawing_examples.py).
"""

import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_font_pictures", ROOT / "scripts/gen_font_pictures.py")
pictures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pictures)

TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin")
EMU = Path(os.environ.get("EMU_BIN") or ROOT / "emulator-rs/target/release/emu")
LIBRARY = Path(os.environ.get("MSTAR_FIRMWARE_LIBRARY") or ROOT / "firmware-library")
UPDATE = next((p for p in (LIBRARY / "up2718q.dat", *LIBRARY.glob("mstar/mst9u4/dell-up2718q/dell-up2718q_M2T102_update-image_*"))
               if p.is_file()), LIBRARY / "up2718q.dat")


def test_the_committed_picture_is_up_to_date():
    assert pictures.main(["--check"]) == 0


def test_a_changed_dot_is_noticed(monkeypatch, tmp_path):
    lines = pictures.LETTERS.read_text().split("\n")
    at = lines.index("BITMAP", lines.index(f"ENCODING {ord('g')}")) + 1
    lines[at] = ("0" if lines[at][0] == "4" else "4") + lines[at][1:]
    changed = tmp_path / "letters.bdf"
    changed.write_text("\n".join(lines))
    monkeypatch.setattr(pictures, "LETTERS", changed)
    assert pictures.main(["--check"]) == 1


def test_the_page_quotes_the_first_row_of_the_letter():
    rows, boxes = pictures.letters()
    top = boxes[ord("g")][2]
    row = rows[ord("g")][top][:12]
    value = 0
    for v in row:
        value = value << 2 | v
    page = (ROOT / "docs/osd/fonts.md").read_text()
    assert " ".join(f"{v:02b}" for v in row) in page
    assert value.to_bytes(3, "big").hex(" ").upper() in page


def test_every_letter_of_the_demo_is_there_and_no_other():
    rows, boxes = pictures.letters()
    assert {chr(c) for c in rows} == set(pictures.wanted())
    assert set(rows) == set(boxes)
    for code, box in boxes.items():
        assert code == 32 or any(map(any, rows[code])), chr(code)
        assert 0 < box[1] < pictures.CELL


def test_source_and_licence_are_named():
    text, notices = pictures.LETTERS.read_text(), (ROOT / "THIRD_PARTY_NOTICES.md").read_text()
    licence = (ROOT / "LICENSES/OFL-1.1.txt").read_text()
    owner = licence.split("\n")[0]
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence and owner.startswith("Copyright 2011 The Roboto Project Authors")
    assert owner in text and owner in notices and "LICENSES/OFL-1.1.txt" in text and "scripts/roboto_letters.bdf" in notices


@pytest.mark.skipif(not (EMU.is_file() and UPDATE.is_file() and (TOOLS / "clang").is_file()),
                    reason="needs the compiler, the emulator and Dell's update file")
def test_the_demo_picture_shows_these_letters(tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setenv("EMU_BIN", str(EMU))
    monkeypatch.setenv("AEON_LLVM_BIN", str(TOOLS))
    before, out = UPDATE.stat(), tmp_path / "text.png"
    pictures.demo(UPDATE, out)
    after = UPDATE.stat()
    assert (after.st_mtime_ns, after.st_size) == (before.st_mtime_ns, before.st_size)
    with Image.open(out) as new, Image.open(pictures.DEMO_PNG) as committed:
        assert new.convert("RGB").tobytes() == committed.convert("RGB").tobytes()
        # "Left" begins at 20, 10 in a box 50 high (text.c): each dot is a share of white over the paper, as font-letter.svg says
        drawing, _ = pictures.line("Left", *pictures.letters())
        paper, white = new.getpixel((5, 5)), new.getpixel(next(
            (20 + x, 19 + y) for y, row in enumerate(drawing) for x, v in enumerate(row) if v == 3))
        for y, row in enumerate(drawing):
            for x, v in enumerate(row):
                share = tuple((b * (255 - 85 * v) + w * 85 * v) // 255 for b, w in zip(paper, white))
                assert new.getpixel((20 + x, 19 + y)) == share, (x, y)
