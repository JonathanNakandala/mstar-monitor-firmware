#!/usr/bin/env python3
"""Draw the pictures of the documentation that show letters, with letters of the free font Roboto.

    python scripts/gen_font_pictures.py                     # draw docs/osd/images/font-letter.svg
    python scripts/gen_font_pictures.py --check             # say whether the committed picture is up to date
    python scripts/gen_font_pictures.py --demo FILE         # run examples/drawing/text.c in the emulator with these letters
    python scripts/gen_font_pictures.py --convert Roboto.ttf    # make the letters again from the font file

The letters are in `scripts/roboto_letters.bdf`, already in the monitor's form: 2 bits a dot, in a cell of 32 x 32.
`--demo` needs the emulator, the compiler and Dell's update file for the UP2718Q, version M2T102. It puts the letters into a
copy of that file in a temporary folder, which is deleted at the end. No file for a monitor is kept.
"""

from __future__ import annotations

import argparse
import dataclasses
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "calibration", ROOT / "mstarfw" / "src"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from mstarfw.codecs.resources import FONT_TAG, Font  # noqa: E402
from mstarfw.formats import fontboxes, fontexchange, fontformats  # noqa: E402
from tables.svg import INK, SOFT, Svg  # noqa: E402

LETTERS = ROOT / "scripts" / "roboto_letters.bdf"
LETTER_SVG = ROOT / "docs" / "osd" / "images" / "font-letter.svg"
DEMO_PNG = ROOT / "docs" / "osd" / "images" / "demo-text.png"

CELL, BPP = 32, 2
SIZE, BASE = 18, 23  # Roboto at 18 dots has capitals 13 dots high; they stand on the same row of the cell as Dell's
GAP = 1  # dots between two letters, besides the width in the box (docs/osd/fonts.md)
FONT_PART = 0x0112  # the font that nearly all texts of the UP2718Q use
UNUSED = range(0x0250, 0x02A9)  # phonetic signs in it that no menu text uses: they make room (docs/osd/fonts.md)

WORD, SHOWN = "Brightness", 3  # the line of the picture, and which of its letters is followed: the g
PAPER, TEXT = (32, 40, 56), (248, 208, 64)  # colours of the picture, made up
MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'

NOTICE = """\
COMMENT Letters of the font Roboto, Regular, drawn at 18 dots with four shades.
COMMENT Copyright 2011 The Roboto Project Authors (https://github.com/googlefonts/roboto-classic)
COMMENT Taken from https://github.com/google/fonts/tree/main/ofl/roboto and changed: only the letters below, as dots.
COMMENT Licence: SIL Open Font License 1.1, see LICENSES/OFL-1.1.txt. It holds for this file, not for the rest of the project.
COMMENT Made by scripts/gen_font_pictures.py --convert"""


# ---- the letters ---------------------------------------------------------------------------------------------


def empty_font() -> Font:
    """A font in the monitor's format without any letters: header of the UP2718Q's kind, nothing of Dell's."""
    return Font(header=(FONT_TAG, BPP, 0, CELL, CELL, 1, 0, 128, 128, 0, CELL * CELL * BPP // 8, 128, 0), pad=bytes(76),
                bbox=[], blocks=[], glyphs=[], stride=CELL * CELL * BPP // 8)


def wanted() -> str:
    """The letters that the two pictures need: the word here and every text of the demo."""
    source = (ROOT / "examples" / "drawing" / "text.c").read_text(encoding="utf-8")
    texts = "".join(re.findall(r'u"([^"]*)"', re.sub(r"/\*.*?\*/", "", source, flags=re.S)))
    texts = re.sub(r"\\u([0-9a-f]{4})", lambda m: chr(int(m[1], 16)), texts)
    return "".join(sorted(set(WORD + texts + "0123456789.")))


def convert(ttf: Path) -> str:
    """The letters as a BDF text. DWIDTH is the letter's own width in Roboto, rounded to dots."""
    from PIL import ImageFont

    face = ImageFont.truetype(str(ttf), SIZE)
    font, codes = empty_font(), [ord(c) for c in wanted()]
    drawn = fontexchange.render_codes(str(ttf), SIZE, codes, font, baseline=BASE, center=False)
    out = ["STARTFONT 2.1", NOTICE, "FONT Roboto-Regular-18", f"SIZE {SIZE} 75 75 {BPP}",
           f"FONTBOUNDINGBOX {CELL} {CELL} 0 {BASE - CELL}", f"CHARS {len(codes)}"]
    for code in codes:
        left, width, top, height = fontboxes.ink(drawn[code]) or (0, 0, 0, 0)
        out += [f"STARTCHAR U+{code:04X}", f"ENCODING {code}", f"DWIDTH {round(face.getlength(chr(code)))} 0",
                f"BBX {width} {height} {left} {BASE - top - height if height else 0}", "BITMAP"]
        for row in drawn[code][top : top + height]:
            out.append(fontexchange._row_hex(row[left : left + width], BPP))
        out.append("ENDCHAR")
    return "\n".join([*out, "ENDFONT", ""])


def letters() -> tuple[dict[int, list[list[int]]], dict[int, tuple[int, int, int, int]]]:
    """For each code the 32 x 32 dots, 0 to 3, and the box: left, width, top, height. The box holds Roboto's own white space
    at the sides, less the gap that the monitor adds."""
    text = LETTERS.read_text(encoding="utf-8")
    rows = fontexchange.read_bdf(text, empty_font())
    advance = {int(c): int(w) for c, w in re.findall(r"^ENCODING (\d+)\nDWIDTH (\d+) 0$", text, re.M)}
    boxes = {}
    for code, drawing in rows.items():
        ink = fontboxes.ink(drawing)
        boxes[code] = (0, advance[code] - GAP, *(ink[2:] if ink else (0, 0)))
    return rows, boxes


def stored(font: Font, rows, boxes) -> Font:
    """`font` with these letters in place of its own, each with the box given."""
    new = fontformats.add_glyphs(font, rows)
    place = fontformats.code_map(new)
    bbox = list(new.bbox)
    for code, box in boxes.items():
        fontboxes.check_covers(new, rows[code], box, f"U+{code:04X}")
        bbox[place[code]] = box
    return dataclasses.replace(new, bbox=bbox)


def line(text: str, rows, boxes) -> tuple[list[list[int]], list[int]]:
    """The dots of a line of text, and where each letter's cell starts: the next one after the box's width and the gap."""
    at, starts = 0, []
    for ch in text:
        starts.append(at)
        at += boxes[ord(ch)][1] + GAP
    out = [[0] * at for _ in range(CELL)]
    for ch, x0 in zip(text, starts):
        for y, row in enumerate(rows[ord(ch)]):
            for x, v in enumerate(row):
                if v and x0 + x < at:
                    out[y][x0 + x] = max(out[y][x0 + x], v)
    return out, starts


# ---- the picture ---------------------------------------------------------------------------------------------


def shade(v: int) -> str:
    """The text colour over the background: none, one third, two thirds or all of it."""
    top = (1 << BPP) - 1
    return "#" + "".join(f"{(b * (top - v) + t * v) // top:02x}" for b, t in zip(PAPER, TEXT))


def dots(s: Svg, drawing, x: float, y: float, step: float) -> None:
    """Rows of dots; neighbours of the same shade are one rectangle."""
    for r, row in enumerate(drawing):
        start = 0
        for c in range(1, len(row) + 1):
            if c == len(row) or row[c] != row[start]:
                if row[start]:
                    s.rect(x + start * step, y + r * step, (c - start) * step, step, shade(row[start]))
                start = c


def mono(s: Svg, x: float, y: float, words: str, size: float, fill: str = INK, anchor: str = "start") -> None:
    s.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" {MONO}>{words}</text>')


def letter_svg() -> str:
    rows, boxes = letters()
    code = ord(WORD[SHOWN])
    glyph = rows[code]
    font = stored(empty_font(), rows, boxes)
    data = Font.parse(fontformats.finalise(font))  # what is drawn went through the monitor's format and back
    index = data.index(code)
    left, width, top, height = data.bbox[index]
    if data.glyph_pixels(index) != glyph:
        raise ValueError("the letter does not come back from the monitor's format")
    raw = data.glyphs[index]
    per_row = CELL * BPP // 8
    show = 4 * ((left + width + 3) // 4)  # whole bytes
    if any(v for row in glyph for v in row[show:]):
        raise ValueError("the letter is wider than the part that is shown")

    s = Svg(900, 852, f"From the stored dots of a letter to a line of text: {WORD[SHOWN]} of the font Roboto")
    s.text(20, 30, "One letter, from the font to the screen", size=19, weight="600")
    s.text(20, 52, "The letter is Roboto, a free font. The format, 32 x 32 dots with 2 bits each, is the monitor's.", size=14, fill=SOFT)

    # 1: stored
    step, x0, y0 = 26, 20, 126
    s.text(x0, 88, "1  Stored: two bits for each dot", weight="600")
    s.text(x0, 108, f"rows {top} to {top + height - 1} of 32", size=13, fill=SOFT)
    s.text(x0 + show * step + 20, 108, f"first {show // 4} of the {per_row} bytes", size=13, fill=SOFT)
    for r in range(top, top + height):
        y = y0 + (r - top) * step
        for c in range(show):
            v = glyph[r][c]
            s.rect(x0 + c * step, y, step, step, "#e3ecf8" if v else "#ffffff", "#c2c2c2")
            mono(s, x0 + (c + 0.5) * step, y + 18, f"{v:02b}", 13, INK if v else "#767676", "middle")
        for c in range(4, show, 4):  # where the next byte begins
            s.line(x0 + c * step, y, x0 + c * step, y + step, "#5c5c5c", 1.5)
        cells = raw[r * per_row : r * per_row + show // 4]
        mono(s, x0 + show * step + 20, y + 18, cells.hex(" ").upper(), 14)

    # 2: shades
    x1 = 540
    s.text(x1, 88, "2  Each value is a share of the text colour", weight="600")
    s.text(x1, 108, "mixed over what is behind; there is no palette", size=13, fill=SOFT)
    for v, words in enumerate(("nothing", "one third", "two thirds", "all of it")):
        y = 126 + v * 30
        s.rect(x1, y, 22, 22, shade(v), "#767676")
        mono(s, x1 + 34, y + 16, f"{v:02b}", 14)
        s.text(x1 + 64, y + 16, words, size=14)

    # 3: the tile
    step3, y3 = 7, 310
    s.text(x1, y3 - 30, "3  The tile: the whole cell", weight="600")
    s.text(x1, y3 - 10, "32 x 32 dots, mostly empty", size=13, fill=SOFT)
    s.rect(x1, y3, CELL * step3, CELL * step3, shade(0))
    dots(s, glyph, x1, y3, step3)
    s.parts.append(f'<rect x="{x1 + left * step3}" y="{y3 + top * step3}" width="{width * step3}" height="{height * step3}" '
                   'fill="none" stroke="#f47230" stroke-width="2"/>')
    bx = x1 + CELL * step3 + 14
    s.text(bx, y3 + top * step3 + 14, "The box", size=14, weight="600")
    for n, words in enumerate((f"left {left}", f"width {width}", f"top {top}", f"height {height}")):
        s.text(bx, y3 + top * step3 + 34 + n * 18, words, size=13)

    # 4: the line
    y4, step4 = 610, 8
    drawing, starts = line(WORD, rows, boxes)
    wide = len(drawing[0])
    s.text(20, y4 - 38, "4  In its place in a line of text", weight="600")
    s.text(20, y4 - 18, f"The next letter starts after the width in the box and a gap of {GAP} dot. The word is made up for this picture.",
           size=13, fill=SOFT)
    first, last = 7, 29  # the empty rows of the cell above and below are left out
    s.rect(20, y4, 860, (last - first) * step4, shade(0))
    lx = 20 + (860 - wide * step4) / 2
    dots(s, drawing[first:last], lx, y4, step4)
    gx = lx + starts[SHOWN] * step4
    s.parts.append(f'<rect x="{gx:.1f}" y="{y4 + 1}" width="{width * step4}" height="{(last - first) * step4 - 2}" fill="none" '
                   'stroke="#f47230" stroke-width="2"/>')
    y = y4 + (last - first) * step4 + 24
    s.text(20, y, "The format was read from firmware files. Shades and spacing are as in the emulator. The box here holds Roboto's own "
           "white space", size=13, fill=SOFT)
    s.text(20, y + 18, "at the sides; most of Dell's boxes end at the ink.", size=13, fill=SOFT)
    return s.document()


# ---- the demo ------------------------------------------------------------------------------------------------


def changed_file(source: Path, out: Path) -> None:
    """A copy of the firmware file whose menu font has our letters. Only for the emulator."""
    from mstarfw.image import extract

    data = source.read_bytes()
    font = Font.parse(extract.FirmwareImage.parse(data).part(FONT_PART).content)
    if (font.width, font.height, font.bpp, font.boxed) != (CELL, CELL, BPP, False):
        raise SystemExit("The menu font of this file has another form.")
    font = fontformats.remove_codes(font, [c for c in UNUSED if c in fontformats.code_map(font)])
    new = fontformats.finalise(stored(font, *letters()))
    out.write_bytes(extract.replace_partition(data, FONT_PART, new, acknowledge_possible_signature=True)[0])


def demo(source: Path, picture: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "emulator-only.dat"
        changed_file(source, copy)
        subprocess.run([sys.executable, ROOT / "examples" / "drawing" / "demo.py", copy, "text", "--out", picture], check=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--check", action="store_true", help="change nothing; exit 1 if the committed picture is out of date")
    what.add_argument("--demo", type=Path, metavar="FILE", help="draw the text demo with these letters, in the emulator")
    what.add_argument("--convert", type=Path, metavar="TTF", help="make scripts/roboto_letters.bdf again")
    ap.add_argument("--out", type=Path, default=DEMO_PNG, help="with --demo: the picture to write (docs/osd/images/demo-text.png)")
    args = ap.parse_args(argv)
    if args.convert:
        LETTERS.write_text(convert(args.convert), encoding="utf-8")
        return 0
    if args.demo:
        demo(args.demo, args.out)
        print("The letters in this picture are Roboto. In the unchanged file they are Dell's.")
        return 0
    if args.check:
        if LETTER_SVG.is_file() and LETTER_SVG.read_text(encoding="utf-8") == letter_svg():
            return 0
        print(f"out of date: {LETTER_SVG.relative_to(ROOT)}")
        return 1
    LETTER_SVG.write_text(letter_svg(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
